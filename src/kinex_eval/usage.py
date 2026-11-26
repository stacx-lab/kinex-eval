"""Token accounting with explicit coverage; cache and reasoning are subsets."""

import json
from importlib.metadata import version
from pathlib import Path

from .agent_adapters.request_policy import USAGE_ACCOUNTING
from .io import read_json, write_json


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


def native_usage(trace):
    records = []
    for message in trace.get("messages", []):
        if message.get("stopReason") in {"error", "aborted"} and not any(
                (message.get("usage") or {}).get(key) for key in ("inputTokens", "outputTokens")):
            continue
        usage = message.get("usage")
        if not usage:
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
        records.append(record)
    result = aggregate(records, "Kinex native trace")
    if trace.get("usage_source") == "pi-normalized":
        result.update(source="Pi normalized session usage", usage_source="pi-normalized",
                      cache_coverage=trace.get("cache_coverage"),
                      reasoning_coverage=trace.get("reasoning_coverage"))
    # Native messages can combine retries. They do not identify provider responses.
    result["usage_message_count"] = result.pop("response_count")
    result["response_count"] = None
    return result


def provider_usage(events, *, accounting=USAGE_ACCOUNTING):
    records, seen, sources = [], {}, set()
    for event in events:
        if event.get("event") not in {"response.completed", "response.incomplete", "response.failed"}:
            continue
        if accounting == "successful-responses" and event.get("event") != "response.completed":
            continue
        response = event.get("response") or {}
        if (accounting == USAGE_ACCOUNTING and event.get("event") != "response.completed"
                and response.get("usage") is None):
            continue
        usage = response.get("usage") or {}
        sources.add(event.get("usage_source"))
        identifier = response.get("id")
        if identifier:
            if identifier in seen:
                if seen[identifier] != usage:
                    raise ValueError("Conflicting usage for the same provider response")
                continue
            seen[identifier] = usage
        input_detail, output_detail = usage.get("input_tokens_details") or {}, usage.get("output_tokens_details") or {}
        input_tokens, output_tokens = count(usage.get("input_tokens")), count(usage.get("output_tokens"))
        cached, reasoning = count(input_detail.get("cached_tokens")), count(output_detail.get("reasoning_tokens"))
        cache_write = count(input_detail.get("cache_write_tokens"))
        records.append({"input_tokens": input_tokens, "output_tokens": output_tokens,
                        "response_id": identifier, "model": response.get("model"),
                        "service_tier": response.get("service_tier"), "timestamp": event.get("timestamp"),
                        "cached_input_tokens": cached,
                        "cache_write_input_tokens": cache_write,
                        "cache_write_reported_input_tokens": input_tokens if cache_write is not None else None,
                        "reasoning_output_tokens": reasoning,
                        "cache_reported_input_tokens": input_tokens if cached is not None else None,
                        "reasoning_reported_output_tokens": output_tokens if reasoning is not None else None})
    result = aggregate(records, "Provider terminal response usage")
    result["cache_write_basis"] = "provider-reported"
    if sources == {"pi-normalized"}:
        result.update(source="Pi normalized terminal message usage", usage_source="pi-normalized",
                      cache_coverage="normalized-values", reasoning_coverage="normalized-values")
        result["usage_message_count"] = result["response_count"]
        result["response_count"] = None
        result["cache_write_basis"] = "pi-normalized-counter"
    result["response_ids_complete"] = len(seen) == len(records)
    if accounting:
        result["accounting"] = accounting
    return result


def audited_usage(events):
    """Reconcile actual HTTP attempts with raw terminal usage, including retries."""
    authorization_failed = any(e.get("event") == "request.rejected" and e.get("status") in {401, 403}
                               for e in events)
    attempt_count = len({e["attempt_id"] for e in events if e.get("event") == "request.started"})
    successful_only = any(e.get("event") == "audit.started"
                          and e.get("accounting") == "successful-responses" for e in events)
    reported_only = any(e.get("event") == "audit.started"
                        and e.get("accounting") == "reported-responses" for e in events)
    excluded = set()
    if successful_only:
        failed_requests = {e["request_id"] for e in events if e.get("request_id")
                           and e.get("event") in {"message.failed", "message.incomplete"}}
        excluded = {e["attempt_id"] for e in events if e.get("attempt_id") and (
            e.get("event") in {"request.failed", "request.rejected", "response.failed", "response.incomplete"}
            or e.get("request_id") in failed_requests)}
        events = [e for e in events if e.get("attempt_id") not in excluded]
    elif reported_only:
        failed = {e["attempt_id"] for e in events if e.get("event") in {
            "request.failed", "response.failed", "response.incomplete"}}
        # Preserve returned usage even for failed responses. Only failures with
        # no usage are excluded; old audits retain their original accounting.
        reported = {e.get("attempt_id") for e in events if e.get("usage_source") == "provider-raw"
                    and (e.get("response") or {}).get("usage") is not None}
        excluded = failed - reported
        events = [e for e in events if e.get("attempt_id") not in excluded]
    result = provider_usage(events, accounting="successful-responses" if successful_only
                            else USAGE_ACCOUNTING if reported_only else None)
    started = {e["attempt_id"] for e in events if e.get("event") == "request.started"}
    rejected = {e["attempt_id"] for e in events if e.get("event") == "request.rejected"}
    terminals = {e["attempt_id"] for e in events if e.get("usage_source") == "provider-raw"
                 and e.get("event") in {"response.completed", "response.failed", "response.incomplete"}}
    unresolved = started - rejected - terminals
    unresolved.update(e["attempt_id"] for e in events if e.get("event") == "request.unresolved")
    if unresolved:
        # Returned responses provide lower bounds, not totals for all HTTP attempts.
        for field in ("input_tokens", "output_tokens", "cached_input_tokens",
                      "cache_write_input_tokens", "reasoning_output_tokens",
                      "uncached_input_tokens", "cache_hit_rate", "fresh_input_tokens",
                      "cache_read_input_tokens", "total_tokens"):
            result[field] = None
        result["input_breakdown_complete"] = False
    result.update(usage_source="provider-raw", request_attempts=attempt_count,
                  rejected_attempts=len(rejected), unresolved_attempts=sorted(unresolved),
                  audit_complete=bool(started) and not unresolved and terminals | rejected == started
                  and result["response_ids_complete"])
    if reported_only:
        result["accounting"] = "reported-responses"
        result["unestimated_attempts"] = sorted(excluded)
    if successful_only:
        result["excluded_failed_attempts"] = sorted(excluded)
        result["session_complete"] = any(e.get("event") == "session.completed" for e in events)
        result["authorization_failed"] = authorization_failed and not result["session_complete"]
        result["session_end_reason"] = next((e.get("reason") for e in reversed(events)
                                             if e.get("event") == "session.completed"), None)
        result["audit_complete"] &= result["session_complete"]
    return result


def require_complete_usage(values):
    fields = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens",
              "fresh_input_tokens", "reasoning_output_tokens")
    if values and values.get("usage_source") == "claude-native":
        # Claude can omit thinking counts; input/output/cache still reconcile fully.
        fields = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens",
                  "fresh_input_tokens")
    if (not values or not values.get("response_ids_complete")
            or values.get("audit_complete") is not True
            or any(values.get(field) is None for field in fields)):
        raise RuntimeError("Reported response usage is incomplete; retain this attempt for review")


def codex_usage(rows):
    events, unidentified = [], 0
    for row in rows:
        if row.get("type") != "token_usage_record":
            continue
        payload = row.get("payload") or {}
        if not payload.get("response_id"):
            unidentified += 1
            continue
        usage = payload.get("usage") or {}
        events.append({"event": "response.completed", "response": {
            "id": payload["response_id"], "usage": {
                "input_tokens": usage.get("input_tokens"),
                "output_tokens": usage.get("output_tokens"),
                "input_tokens_details": {"cached_tokens": usage.get("cached_input_tokens"),
                                         "cache_write_tokens": usage.get("cache_write_input_tokens")},
                "output_tokens_details": {"reasoning_tokens": usage.get("reasoning_output_tokens")}}}})
    if not events:
        return None
    result = provider_usage(events)
    result["cache_write_basis"] = "codex-native-counter"
    result.update(source="Codex token_usage_record per response", unidentified_usage_records=unidentified)
    if unidentified:
        raise ValueError("Codex usage records without response identity cannot be deduplicated")
    return result


def claude_usage(rows, events):
    """Reconcile all native sessions with cumulative per-model CLI counters.

    Streamed content blocks share a message ID and initially contain incomplete
    usage. Persisted messages contain the final usage. The last modelUsage is
    cumulative across main turns, compaction and subagents; result.usage is not.
    """
    messages, unidentified = {}, 0
    for row in rows:
        message = row.get("message") or {}
        if row.get("type") != "assistant" or message.get("model") == "<synthetic>":
            continue
        if not message.get("id"):
            unidentified += 1
            continue
        identifier = message["id"]
        previous = messages.get(identifier)
        if previous is not None and previous.get("usage") != message.get("usage"):
            raise ValueError("Conflicting final Claude usage for the same provider response")
        messages[identifier] = message
    records, per_model = [], {}
    for message in messages.values():
        usage = message.get("usage") or {}
        fresh, write, cached, output = [count(usage.get(key)) for key in (
            "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")]
        input_tokens = total([fresh, write, cached])
        thinking = count((usage.get("output_tokens_details") or {}).get("thinking_tokens"))
        record = {"input_tokens": input_tokens, "output_tokens": output,
                  "cached_input_tokens": cached, "cache_write_input_tokens": write,
                  "cache_reported_input_tokens": input_tokens if cached is not None else None,
                  "cache_write_reported_input_tokens": input_tokens if write is not None else None,
                  "reasoning_output_tokens": thinking,
                  "reasoning_reported_output_tokens": output if thinking is not None else None}
        records.append(record)
        per_model.setdefault(message.get("model"), []).append(record)
    result = aggregate(records, "Claude Code native sessions reconciled with modelUsage")
    terminals = [e for e in events if e.get("type") == "result"]
    last = terminals[-1] if terminals else {}
    native_models = last.get("modelUsage") or {}
    # Vertex can report a context-window alias in modelUsage while the session
    # uses canonicalModel. Use the explicit mapping, never guessed model names.
    aliases = {name: usage.get("canonicalModel", name) for name, usage in native_models.items()}
    grouped = {}
    for model, records in per_model.items():
        grouped.setdefault(aliases.get(model, model), []).extend(records)
    observed = {model: aggregate(records, "Claude Code native sessions")
                for model, records in grouped.items()}
    fields = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens")
    cumulative = {aliases[model]: {
        "input_tokens": total([count(usage.get(key)) for key in (
            "inputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")]),
        "output_tokens": count(usage.get("outputTokens")),
        "cached_input_tokens": count(usage.get("cacheReadInputTokens")),
        "cache_write_input_tokens": count(usage.get("cacheCreationInputTokens"))}
        for model, usage in native_models.items()}
    reconciled = bool(messages and terminals) and set(observed) == set(cumulative) and all(
        observed[model][key] is not None and observed[model][key] == cumulative[model][key]
        for model in observed for key in fields)
    result.update(usage_source="claude-native", accounting=USAGE_ACCOUNTING,
                  response_ids_complete=bool(messages) and not unidentified,
                  audit_complete=reconciled and not unidentified,
                  reasoning_coverage="native-values",
                  unidentified_usage_records=unidentified,
                  model_usage=native_models, models=sorted(per_model),
                  completed_turns=sum(not e.get("is_error") for e in terminals),
                  failed_turns=sum(bool(e.get("is_error")) for e in terminals),
                  reported_retry_events=sum(e.get("subtype") == "api_retry" for e in events),
                  request_attempts=None,
                  estimated_cost_usd=last.get("total_cost_usd"),
                  cost_basis="native list-price estimate; actual charge unknown")
    if not reconciled:
        for key in (*fields, "reasoning_output_tokens", "uncached_input_tokens", "cache_hit_rate",
                    "fresh_input_tokens", "cache_read_input_tokens", "total_tokens"):
            result[key] = None
        result["input_breakdown_complete"] = False
    result["cache_write_basis"] = "claude-native-counter"
    return result


def claude_events(directory):
    path = Path(directory) / "claude-code.txt"
    events = []
    if path.is_file():
        for line in path.read_text().splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                events.append(row)
    return events


def audit_usage(directory):
    """Adapter-only reconciliation of native counters and request coverage."""
    directory = Path(directory)
    trace = directory / "trace.json"
    audit = directory / "provider-requests.jsonl"
    if audit.is_file():
        rows = [json.loads(line) for line in audit.read_text().splitlines() if line.strip()]
        if any(row.get("event") == "audit.started" for row in rows):
            return audited_usage(rows)
        result = provider_usage(rows)
        # Pi hooks expose normalized messages, not raw terminal usage, and can
        # omit SDK-internal compaction messages. The native session covers those.
        if result.get("usage_source") == "pi-normalized" and trace.is_file():
            return native_usage(json.loads(trace.read_text()))
        if result.get("usage_message_count"):
            return result
        if result["response_count"]:
            return result
    if trace.is_file():
        return native_usage(json.loads(trace.read_text()))
    rows = [json.loads(line) for path in sorted((directory / "sessions").rglob("*.jsonl"))
            for line in path.read_text().splitlines() if line.strip()]
    if (directory / "claude-code.txt").is_file():
        return claude_usage(rows, claude_events(directory))
    result = codex_usage(rows)
    if result is None:
        return None
    output = directory / "codex.txt"
    events = []
    if output.is_file():
        for line in output.read_text().splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                events.append(event)
    completed = [event.get("usage", {}) for event in events if event.get("type") == "turn.completed"]
    fields = ("input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens",
              "reasoning_output_tokens")
    totals = {field: total([count(row.get(field)) for row in completed]) for field in fields}
    # Recovered transport errors do not represent missing reported usage.
    # Failed turns can still reconcile all returned usage against Codex's
    # per-turn cumulative counters; execution remains interrupted separately.
    failed = sum(event.get("type") == "turn.failed" for event in events)
    if failed:
        turns = {}
        for row in rows:
            payload = row.get("payload") or {}
            if row.get("type") == "token_usage_record" and payload.get("turn_id"):
                turns[payload["turn_id"]] = payload.get("turn_token_usage") or {}
        totals = ({field: total([count(turn.get(field)) for turn in turns.values()])
                   for field in fields} if len(turns) == len(completed) + failed else {})
    elif completed and any(row.get("type") == "compacted" for row in rows):
        # CLI turn.completed can omit compaction responses. Accept them only
        # with native identity links and matching per-turn cumulative counters.
        records = {row["payload"]["response_id"]: row["payload"] for row in rows
                   if row.get("type") == "token_usage_record"}
        compact = [row["payload"] for row in rows if row.get("type") == "compacted"]
        identifiers = {item.get("compaction_response_id") for item in compact}
        turns = {record["turn_id"]: record.get("turn_token_usage") or {}
                 for record in records.values() if record.get("turn_id")}
        if (len(identifiers) == len(compact) and len(turns) == len(completed)
                and all(item.get("compaction_response_id") in records
                        and item.get("latest_token_usage_record") == records[item["compaction_response_id"]]
                        for item in compact)):
            combined = {field: total([totals[field], total([
                count(records[identifier]["usage"].get(field)) for identifier in identifiers])])
                for field in fields}
            if all(combined[field] is not None and combined[field] == total([
                    count(turn.get(field)) for turn in turns.values()]) for field in fields):
                totals = combined
                result["compaction_response_count"] = len(compact)
    result.update(completed_turns=len(completed), failed_turns=failed,
                  audit_complete=bool(completed or failed)
                  and all(totals.get(field) is not None and totals[field] == result[field] for field in fields))
    return result


def load_usage(directory):
    """Read the adapter's sealed accounting result; never recount raw logs."""
    path = Path(directory) / "usage-audit.json"
    return read_json(path) if path.is_file() else None


def populate_usage(agent, context):
    """Parse once in the Harbor adapter, reconcile coverage, and seal one result.

    Stock Codex/Claude converters and the Kinex converter all produce ATIF.
    Native audits validate these metrics; they cannot replace missing or
    conflicting Harbor totals. Consumers need neither Harbor nor native parsers.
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
    if trajectory and trajectory.agent.name == "claude-code":
        thinking = [((step.metrics.extra or {}).get("output_tokens_details") or {}).get("thinking_tokens")
                    for step in trajectory.steps if step.metrics and step.model_name != "<synthetic>"]
        counts["reasoning_output_tokens"] = total([count(value) for value in thinking])
    mismatches = {}
    for key, value in counts.items():
        # Harbor 0.22 Codex serializes explicit zero totals as null. Restore only
        # audit-proven zeros; unknown counters never acquire synthetic coverage.
        if (trajectory and trajectory.agent.name == "codex" and metrics
                and key in {"input_tokens", "output_tokens", "cached_input_tokens"}
                and value is None and audit.get(key) == 0):
            value = 0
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
    context.n_input_tokens = values["input_tokens"]
    context.n_output_tokens = values["output_tokens"]
    context.n_cache_tokens = values["cached_input_tokens"]
    pricing = getattr(agent, "pricing", None)
    if pricing:
        from .pricing import estimate_usage

        values["cost"] = estimate_usage(values, pricing)
        values["cost_usd"] = values["cost"]["cost_usd"]
        write_json(agent.logs_dir / "cost-audit.json", values["cost"])
    context.cost_usd = values.get("cost_usd")
    context.metadata = {**(context.metadata or {}), "token_usage": values}
    write_json(agent.logs_dir / "usage-audit.json", values)
    return values
