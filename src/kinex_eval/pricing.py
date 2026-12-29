"""Frozen, explicit USD API-equivalent rates applied to individual usage records."""

import hashlib
import json
import math
from datetime import date
from decimal import Decimal

RATE_FIELDS = ("input", "cache_read", "cache_write", "output")


def validate_pricing(pricing, model, service_tier=None):
    if not isinstance(pricing, dict) or pricing.get("model") != model:
        raise ValueError("pricing.model must match the selected provider/model")
    if pricing.get("service_tier") != (service_tier or "default"):
        raise ValueError("Pricing must name the selected service tier")
    date.fromisoformat(pricing["as_of"])
    if not isinstance(pricing.get("source"), str) or not pricing["source"].startswith("https://"):
        raise ValueError("Pricing requires its authoritative source URL")
    tiers = pricing.get("tiers", [])
    thresholds = [t.get("above_input_tokens") for t in tiers]
    if (not thresholds or thresholds[0] != 0
            or any(type(v) is not int or v < 0 for v in thresholds)
            or thresholds != sorted(set(thresholds))):
        raise ValueError("Pricing tiers must start at zero and increase strictly")
    for tier in tiers:
        if set(tier) != {"above_input_tokens", *RATE_FIELDS} or any(
                type(tier.get(key)) not in (int, float) or not math.isfinite(tier[key]) or tier[key] < 0
                for key in RATE_FIELDS):
            raise ValueError("Each tier requires nonnegative USD-per-million rates for all token classes")
    aliases = pricing.get("response_models", [model.split("/", 1)[-1]])
    if not isinstance(aliases, list) or not aliases or any(not isinstance(v, str) or not v for v in aliases):
        raise ValueError("response_models must list priced provider model IDs")
    return pricing


def estimate_usage(usage, pricing):
    """Missing usage remains unknown; known request costs remain available separately."""
    validate_pricing(pricing, pricing["model"], pricing["service_tier"])
    records = []
    aliases = pricing.get("response_models", [pricing["model"].split("/", 1)[-1]])
    for index, record in enumerate(usage.get("usage_records", [])):
        values = [record.get(key) for key in (
            "input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens")]
        error, cost, threshold = None, None, None
        if any(type(v) is not int or v < 0 for v in values):
            error = "missing_token_breakdown"
        elif values[1] + values[2] > values[0]:
            error = "invalid_token_breakdown"
        elif (usage.get("granularity") == "session" and len(pricing["tiers"]) > 1
              and values[0] > pricing["tiers"][1]["above_input_tokens"]):
            # A session can exceed the long-context threshold with only short prompts.
            error = "missing_per_prompt_usage"
        elif record.get("model") and record["model"] not in aliases:
            error = "unpriced_response_model"
        elif record.get("service_tier") and record["service_tier"] != pricing["service_tier"]:
            error = "unpriced_service_tier"
        else:
            inputs, reads, writes, outputs = values
            tier = pricing["tiers"][0]
            for candidate in pricing["tiers"][1:]:
                if inputs > candidate["above_input_tokens"]:
                    tier = candidate
            threshold = tier["above_input_tokens"]
            cost = sum(Decimal(tokens) * Decimal(str(tier[key])) for tokens, key in zip(
                (inputs - reads - writes, reads, writes, outputs), RATE_FIELDS)) / Decimal(1000000)
        records.append({"usage_index": index, "response_id": record.get("response_id"),
                        "cost_usd": float(cost) if cost is not None else None,
                        "tier_above_input_tokens": threshold, "error": error})
    known = [r["cost_usd"] for r in records if r["cost_usd"] is not None]
    complete = bool(records) and len(known) == len(records) and usage.get("audit_complete") is True
    return {"schema": "kinex-eval/api-cost/1", "kind": "api_equivalent_estimate", "currency": "USD",
            "pricing": pricing, "pricing_sha256": hashlib.sha256(
                json.dumps(pricing, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "cost_usd": math.fsum(known) if complete else None,
            "known_cost_usd": math.fsum(known) if known else None,
            "complete": complete, "priced_records": len(known), "usage_records": len(records),
            "request_attempts": usage.get("request_attempts"),
            "unestimated_attempts": usage.get("unestimated_attempts", []),
            "unresolved_attempts": usage.get("unresolved_attempts", []),
            "excluded_failed_attempts": usage.get("excluded_failed_attempts", []),
            "scope": ("successful responses only; failed requests excluded"
                      if usage.get("accounting") == "successful-responses" else
                      "reported usage including retries; unrecoverable usage is unestimated"),
            "actual_billed_cost_usd": None, "records": records}
