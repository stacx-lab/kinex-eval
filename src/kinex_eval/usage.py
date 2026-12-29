"""Token accounting with explicit coverage; cache and reasoning are subsets."""

import json
import math
import re
from importlib.metadata import version
from pathlib import Path
from statistics import mean

from .io import read_json, write_json

# A provider's refusal of the credentials, as Pi words a failed request.
AUTHORIZATION = re.compile(r"\b(401|403)\b|unauthori[sz]ed|invalid.{0,20}api.?key|authentication", re.I)


def count(value):
    return value if type(value) is int and value >= 0 else None


def total(values):
    return sum(values) if values and all(v is not None for v in values) else None


def fresh_input(record):
    inputs, reads, writes = [count(record.get(key)) for key in (
        "input_tokens", "cached_input_tokens", "cache_write_input_tokens")]
    if None in (inputs, reads, writes):
        return None
    if reads + writes > inputs:
        raise ValueError("Cache reads and writes exceed inclusive input tokens")
    if any(record.get(key) != inputs for key in (
            "cache_reported_input_tokens", "cache_write_reported_input_tokens")):
        return None
    return inputs - reads - writes


def aggregate(records, source):
    fields = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens",
              "reasoning_output_tokens", "cache_reported_input_tokens",
              "cache_write_reported_input_tokens", "reasoning_reported_output_tokens")
    result = {key: total([r.get(key) for r in records]) for key in fields}
    result.update(schema="kinex-eval/token-usage/1", source=source, response_count=len(records),
                  reported_responses={key: sum(r.get(key) is not None for r in records)
                                      for key in fields})
    # Keep normalized records for context-tier pricing without downstream log parsing.
    result["usage_records"] = [{**{key: record.get(key) for key in fields[:5]},
                                **{key: record[key] for key in ("response_id", "model", "service_tier", "timestamp")
                                   if key in record}} for record in records]
    result["known_cached_input_tokens"] = (
        sum(r["cached_input_tokens"] for r in records if r.get("cached_input_tokens") is not None)
        if any(r.get("cached_input_tokens") is not None for r in records) else None)
    for field in ("cache_reported_input_tokens", "cache_write_reported_input_tokens",
                  "reasoning_reported_output_tokens"):
        known = [r[field] for r in records if r.get(field) is not None]
        result[field] = sum(known) if known else None
    for field in ("input_tokens", "output_tokens", "cache_write_input_tokens", "reasoning_output_tokens"):
        known = [r[field] for r in records if r.get(field) is not None]
        result["known_" + field] = sum(known) if known else None
    if result["cache_reported_input_tokens"] != result["input_tokens"]:
        result["cached_input_tokens"] = None
    if result["reasoning_reported_output_tokens"] != result["output_tokens"]:
        result["reasoning_output_tokens"] = None
    if result["cache_write_reported_input_tokens"] != result["input_tokens"]:
        result["cache_write_input_tokens"] = None
    denominator, cached = result["input_tokens"], result["cached_input_tokens"]
    result["cache_hit_rate"] = cached / denominator if denominator and cached is not None else None
    result["uncached_input_tokens"] = (denominator - cached
        if denominator is not None and cached is not None else None)
    # Keep the historical non-read input field; it includes cache writes.
    fresh = [fresh_input(record) for record in records]
    result["fresh_input_tokens"] = total(fresh)
    result["known_fresh_input_tokens"] = (sum(v for v in fresh if v is not None)
                                          if any(v is not None for v in fresh) else None)
    result["reported_responses"]["fresh_input_tokens"] = sum(v is not None for v in fresh)
    result["cache_read_input_tokens"] = cached
    result["input_breakdown_complete"] = result["fresh_input_tokens"] is not None
    result["total_tokens"] = total([result["input_tokens"], result["output_tokens"]])
    result["cost_usd"] = None
    return result


def native_usage(trace, *, accounting=None):
    """Pi's own usage: the counters of the session's messages. With successful-responses accounting, messages
    that ended in an error, an abort or a length stop are left out."""
    records, excluded, costs = [], [], []
    for message in trace.get("messages", []):
        if message.get("stopReason") in {"error", "aborted"} and not any(
                (message.get("usage") or {}).get(key) for key in ("inputTokens", "outputTokens")):
            continue
        usage = message.get("usage")
        if not usage:
            continue
        if accounting == "successful-responses" and message.get("stopReason") in {"error", "aborted", "length"}:
            excluded.append(message.get("id"))
            continue
        record = {target: count(usage.get(source)) for source, target in (
            ("inputTokens", "input_tokens"), ("outputTokens", "output_tokens"),
            ("cachedInputTokens", "cached_input_tokens"),
            ("cacheWriteInputTokens", "cache_write_input_tokens"),
            ("cacheWriteReportedInputTokens", "cache_write_reported_input_tokens"),
            ("reasoningOutputTokens", "reasoning_output_tokens"),
            ("cacheReportedInputTokens", "cache_reported_input_tokens"),
            ("reasoningReportedOutputTokens", "reasoning_reported_output_tokens"))}
        # Historical individual messages predate coverage fields. A present numeric
        # subset then reports the message's whole usage; absence remains unknown.
        for source, coverage, subset, base in (
            ("cacheReportedInputTokens", "cache_reported_input_tokens", "cached_input_tokens", "input_tokens"),
            ("cacheWriteReportedInputTokens", "cache_write_reported_input_tokens", "cache_write_input_tokens", "input_tokens"),
            ("reasoningReportedOutputTokens", "reasoning_reported_output_tokens", "reasoning_output_tokens", "output_tokens")):
            if source not in usage and record[subset] is not None:
                record[coverage] = record[base]
        if message.get("model"):
            record["model"] = message["model"]
        records.append(record)
        costs.append(usage.get("cost_usd"))
    result = aggregate(records, "Kinex native trace")
    if costs and all(type(c) in (int, float) and math.isfinite(c) and c >= 0 for c in costs):
        result["sdk_cost_usd"] = math.fsum(costs) or None
    if trace.get("usage_source") == "pi-normalized":
        result.update(source="Pi normalized session usage", usage_source="pi-normalized",
                      cache_coverage=trace.get("cache_coverage"),
                      reasoning_coverage=trace.get("reasoning_coverage"),
                      cache_write_basis="pi-normalized-counter")
    # Native messages can combine retries. They do not identify provider responses.
    result["usage_message_count"] = result.pop("response_count")
    result["response_count"] = None
    # Session entries are identified, so none is counted twice. The audit is complete when every counted message
    # reports its input, output, cache reads and cache writes.
    result["response_ids_complete"] = True
    result["audit_complete"] = bool(records) and all(
        result[field] is not None for field in ("input_tokens", "output_tokens", "cached_input_tokens",
                                                "cache_write_input_tokens", "fresh_input_tokens"))
    if accounting:
        result["accounting"] = accounting
    if accounting == "successful-responses":
        result["excluded_failed_attempts"] = excluded
    return result


def session_usage(trace, events):
    """A Kinex session's usage, Pi's own (native_usage), with what the launcher's log says of the session: the
    accounting it ran under, how many requests ended, and whether it finished."""
    accounting = next((e.get("accounting") for e in events if e.get("event") == "session.started"), None)
    result = native_usage(trace, accounting=accounting)
    ended = [e for e in events if e.get("event") in {"response.completed", "response.failed", "response.incomplete"}]
    terminal = next((e for e in reversed(events) if e.get("event") in ("session.completed", "session.failed")), {})
    result["request_attempts"] = terminal.get("attempts", len(ended) if ended else None)
    result["unresolved_attempts"] = []
    if accounting == "successful-responses":
        # The failed requests, as the launcher saw them end; a failed message without usage leaves no other trace.
        if ended:  # Legacy provider logs.
            result["excluded_failed_attempts"] = [e.get("request_id") for e in ended if e["event"] != "response.completed"]
        result["session_complete"] = any(e.get("event") == "session.completed" for e in events)
        result["session_end_reason"] = next((e.get("reason") for e in reversed(events)
                                             if e.get("event") == "session.completed"), None)
        refused = any(e.get("event") == "response.failed" and AUTHORIZATION.search(e.get("error") or "")
                      for e in events)
        refused = refused or any(AUTHORIZATION.search(m.get("errorMessage") or "")
                                 for m in trace.get("messages", []))
        result["authorization_failed"] = refused and not result["session_complete"]
        result["audit_complete"] = result["audit_complete"] and result["session_complete"]
    return result


def require_complete_usage(values):
    fields = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens",
              "fresh_input_tokens", "reasoning_output_tokens")
    if values and values.get("usage_source") == "pi-normalized":
        # Pi can omit thinking counts; input/output/cache still reconcile fully.
        fields = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens",
                  "fresh_input_tokens")
    if (not values or not values.get("response_ids_complete")
            or values.get("audit_complete") is not True
            or any(values.get(field) is None for field in fields)):
        raise RuntimeError("Reported response usage is incomplete; retain this attempt for review")


def audit_usage(directory):
    """Pi's session usage, with the launcher's record of the session."""
    directory = Path(directory)
    trace = directory / "trace.json"
    audit = directory / "session-events.jsonl"
    if not audit.exists():
        audit = directory / "provider-requests.jsonl"
    session = directory / "session.jsonl"
    if not (trace.is_file() or session.is_file()):
        return None
    rows = ([json.loads(line) for line in audit.read_text().splitlines() if line.strip()]
            if audit.is_file() else [])
    if trace.is_file():
        native = json.loads(trace.read_text())
    else:
        from .agent_adapters.kinex.trace import trace as project
        native = project([json.loads(line) for line in session.read_text().splitlines() if line.strip()])
    return session_usage(native, rows)


def load_usage(directory):
    """Read the adapter's sealed accounting result; never recount raw logs."""
    path = Path(directory) / "usage-audit.json"
    if not path.is_file():
        return None
    try:
        data = read_json(path)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def populate_usage(agent, context):
    """Parse once in the Harbor adapter, reconcile coverage, and seal one result.

    The Kinex converter produces ATIF. Native audits validate these metrics;
    they cannot replace missing or conflicting Harbor totals. Consumers need
    neither Harbor nor native parsers.
    """
    trajectory, errors = None, []
    try:
        session_dir = agent._get_session_dir()
        if session_dir:
            trajectory = agent._convert_events_to_trajectory(session_dir)
        if trajectory:
            write_json(agent.logs_dir / "trajectory.json", trajectory.to_json_dict())
    except Exception as exc:
        agent.logger.exception("Failed to convert session to Harbor trajectory")
        errors.append(f"trajectory: {type(exc).__name__}: {exc}")
    try:
        audit = audit_usage(agent.logs_dir) or aggregate([], "No native usage")
    except (ValueError, KeyError, TypeError, OSError) as exc:
        audit = aggregate([], "Native usage audit failed")
        errors.append(f"audit: {type(exc).__name__}: {exc}")
    metrics = trajectory.final_metrics if trajectory else None
    extra = (metrics.extra or {}) if metrics else {}
    counts = {
        "input_tokens": metrics.total_prompt_tokens if metrics else None,
        "output_tokens": metrics.total_completion_tokens if metrics else None,
        "cached_input_tokens": metrics.total_cached_tokens if metrics else None,
        "cache_write_input_tokens": extra.get("total_cache_write_input_tokens",
                                              extra.get("total_cache_creation_input_tokens")),
        "reasoning_output_tokens": extra.get("reasoning_output_tokens"),
    }
    mismatches = {}
    for key, value in counts.items():
        if audit.get(key) is not None and value != audit[key]:
            mismatches[key] = {"harbor": value, "native": audit[key]}
        counts[key] = value if value == audit.get(key) else None
    counts.update({key: audit.get(key) for key in (
        "cache_reported_input_tokens", "cache_write_reported_input_tokens",
        "reasoning_reported_output_tokens")})
    normalized = aggregate([counts], "Harbor session metrics")
    values = {**audit, **{key: normalized[key] for key in (
        *counts, "fresh_input_tokens", "uncached_input_tokens", "cache_read_input_tokens",
        "cache_hit_rate", "input_breakdown_complete", "total_tokens")},
        "source": "Harbor session metrics", "parser": f"harbor/{version('harbor')}",
        "audit_source": audit["source"], "harbor_mismatches": mismatches,
        "audit_complete": bool(metrics) and not errors and not mismatches
                          and audit.get("audit_complete") is True}
    if errors:
        values["errors"] = errors
    return save_usage(agent, context, values, pricing=getattr(agent, "pricing", None),
                      reported_cost=values.get("sdk_cost_usd"))


def save_usage(agent, context, values, *, pricing=None, reported_cost=None):
    """Export the same accounting fields to Harbor and the offline report for every host."""
    context.n_input_tokens = values["input_tokens"]
    context.n_output_tokens = values["output_tokens"]
    context.n_cache_tokens = values["cached_input_tokens"]
    if pricing:
        from .pricing import estimate_usage

        values["cost"] = estimate_usage(values, pricing)
    if (type(reported_cost) in (int, float) and math.isfinite(reported_cost) and reported_cost >= 0
            and not (values.get("cost") or {}).get("complete")):
        values["cost"] = {"kind": "host_reported_estimate", "currency": "USD", "complete": True,
                          "cost_usd": reported_cost, "actual_billed_cost_usd": None}
    if cost := values.get("cost"):
        values["cost_usd"] = cost["cost_usd"]
        write_json(agent.logs_dir / "cost-audit.json", cost)
    context.cost_usd = values.get("cost_usd")
    context.metadata = {**(context.metadata or {}), "token_usage": values}
    write_json(agent.logs_dir / "usage-audit.json", values)
    return values


COUNTERS = {
    "n_input_tokens": "input_tokens",
    "n_output_tokens": "output_tokens",
    "n_fresh_input_tokens": "fresh_input_tokens",
    "n_cache_read_tokens": "cached_input_tokens",
    "n_cache_write_tokens": "cache_write_input_tokens",
    "n_reasoning_tokens": "reasoning_output_tokens",
    "n_total_tokens": "total_tokens",
    "cost_usd": "cost_usd",
}
USAGE_FIELDS = tuple(COUNTERS)


def counters(details, harbor):
    if details is not None:
        counts = {key: details.get(field) for key, field in COUNTERS.items()}
        counts["n_cache_tokens"] = counts["n_cache_read_tokens"]
    else:
        counts = {key: harbor.get(key) for key in (*USAGE_FIELDS, "n_cache_tokens")}
        counts["n_cache_read_tokens"] = counts["n_cache_tokens"]
    return counts


def resources(rows):
    """Never replace missing token or cost measurements with zero."""
    result = {"episodes": len(rows)}
    for field in (*USAGE_FIELDS, "wall_time_sec", "steps", "simulation_time_s"):
        values = [(r.get("usage") or {}).get(field) if field in USAGE_FIELDS else r.get(field)
                  for r in rows]
        known = [v for v in values if v is not None]
        complete = len(known) == len(rows)
        result[field] = {"total": sum(known) if complete else None,
                         "mean": mean(known) if complete else None, "reported_episodes": len(known)}
    kinds = {r.get("cost_kind") or ((r.get("usage_details") or {}).get("cost") or {}).get("kind")
             for r in rows}
    result["cost_kind"] = kinds.pop() if len(kinds) == 1 else "mixed"
    return result
