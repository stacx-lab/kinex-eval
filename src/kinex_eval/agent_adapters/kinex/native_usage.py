"""Translate native terminal counters. Never sum cumulative session events."""

import json
import os
import sys
from datetime import date
from pathlib import Path

from kinex_eval.usage import aggregate, count, total


def record(host, usage):
    """Normalize inclusive inputs and outputs, preserving unknown subsets."""
    inputs = count(usage.get("input_tokens"))
    outputs = count(usage.get("output_tokens"))
    if host == "claude":
        reads = count(usage.get("cache_read_input_tokens"))
        writes = count(usage.get("cache_creation_input_tokens"))
        inputs = total([inputs, reads, writes])
        reasoning = count((usage.get("output_tokens_details") or {}).get("thinking_tokens"))
    elif host == "antigravity":
        # agy reports cache reads separately from the uncached prompt. Thinking is part of output.
        reads = count(usage.get("cache_read_tokens"))
        writes = 0  # No separate cache creation charge for implicit caching.
        inputs = total([inputs, reads])
        reasoning = count(usage.get("thinking_tokens"))
    else:
        reads = count(usage.get("cached_input_tokens"))
        writes = count(usage.get("cache_write_input_tokens", 0))
        reasoning = count(usage.get("reasoning_output_tokens"))
    return dict(input_tokens=inputs, output_tokens=outputs, cached_input_tokens=reads,
                cache_write_input_tokens=writes, reasoning_output_tokens=reasoning,
                cache_reported_input_tokens=inputs if reads is not None else None,
                cache_write_reported_input_tokens=inputs if writes is not None else None,
                reasoning_reported_output_tokens=outputs if reasoning is not None else None)


def native_totals(host, summary, parts=()):
    """Only use per-prompt counters for tiered pricing if they reconcile to the final totals."""
    usage = summary.get("usage") or {}
    source = f"{host} session usage"
    try:
        values = aggregate([record(host, usage)] if usage else [], source)
    except (TypeError, ValueError, AttributeError):
        values = aggregate([], source)
        values["errors"] = ["Invalid native usage counters"]
    values["granularity"] = "session"
    if parts:
        try:
            detail = aggregate([record(host, item) for item in parts], source)
        except (TypeError, ValueError, AttributeError):
            detail = None
        if detail and all(detail[k] == values[k] for k in (
                "input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens")):
            values["usage_records"] = detail["usage_records"]
            values["granularity"] = "prompt"
    values.update(accounting="native-session", session_complete=True, response_count=None,
                  audit_complete=values["input_breakdown_complete"] and values["output_tokens"] is not None)
    return values


def antigravity_result(lines):
    """Read agy's stream-json terminal result and optional completed step counters."""
    result, steps = None, {}
    for line in lines:
        item = json.loads(line)
        if item.get("event") == "result":
            result = item["result"]
        if item.get("event") == "step_update":
            step = item["step_update"]
            if step.get("state") == "DONE" and step.get("usage"):
                steps[step["step_index"]] = step["usage"]
    if not result or result.get("status") != "SUCCESS" or result.get("error"):
        raise RuntimeError("Antigravity did not finish successfully")
    return dict(host="antigravity", code=0, session=result.get("conversation_id"),
                answer=result.get("response"), usage=result.get("usage")), list(steps.values())


def codex_prompts(directory):
    """Codex emits a cumulative total and the latest prompt usage, sometimes more than once."""
    files = list(directory.rglob("*.jsonl"))
    if len(files) != 1:
        return []
    parts, previous = [], None
    with files[0].open() as stream:
        for line in stream:
            item = json.loads(line)
            payload = item.get("payload") or {}
            if item.get("type") != "event_msg" or payload.get("type") != "token_count":
                continue
            info = payload.get("info") or {}
            current = info.get("total_token_usage")
            if current and current != previous and info.get("last_token_usage"):
                parts.append(record("codex", info["last_token_usage"]))
                previous = current
    return parts


def catalog_pricing(root, model):
    """Snapshot the selected model's default USD rates from the image's locked Pi catalog."""
    provider, name = model.split("/", 1)
    if provider not in {"openai-codex", "openai", "google"}:
        return None
    catalog = json.loads((root / "dist/providers/data" / f"{provider}.json").read_text())
    version = json.loads((root / "package.json").read_text())["version"]
    for entries in catalog.values():
        if model_spec := entries.get(f"chat:{name}"):
            rates = model_spec["cost"]
            if not (rates["input"] or rates["output"]):
                return None
            tiers = [{"above_input_tokens": t.get("inputTokensAbove", 0), "input": t["input"],
                      "output": t["output"], "cache_read": t["cacheRead"], "cache_write": t["cacheWrite"]}
                     for t in [rates, *rates.get("tiers", [])]]
            return dict(model=model, service_tier="default", tiers=tiers, as_of=date.today().isoformat(),
                        source=f"https://registry.npmjs.org/@earendil-works/pi-ai/{version}")
    return None


if __name__ == "__main__":
    # Run inside the disposable agent container. Export only counters and rates.
    root = Path(os.environ["KINEX_PI_ROOT"]) / "node_modules/@earendil-works/pi-ai"
    try:
        rates = catalog_pricing(root, sys.argv[1])
    except (OSError, KeyError, ValueError, TypeError):
        rates = None
    print(json.dumps(dict(pricing=rates, parts=codex_prompts(Path(".codex/sessions")))))
