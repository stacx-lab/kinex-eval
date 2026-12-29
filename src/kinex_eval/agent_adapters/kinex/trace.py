"""Preserve Pi session evidence and project it into kinex-eval's reporting trace."""

import json
import shutil
import sys
from pathlib import Path


def trace(rows):
    header = next(row for row in rows if row.get("type") == "session")
    messages, calls = [], {}
    seen_system = False
    for row in rows:
        kind = row.get("type")
        if kind not in {"message", "custom_message", "compaction", "branch_summary", "usage"}:
            continue
        native = row.get("message", {}) if kind == "message" else row
        role = native.get("role", "context")
        message = {"id": row["id"], "role": role, "timestamp": row.get("timestamp"), "parts": []}
        if kind != "message":
            message["context"] = True
        content = native.get("content", native.get("summary", []))
        if role == "system":
            if sections := native.get("sections"):
                # Pi stores the initial prompt and subsequent named patches in sections.
                base = content if isinstance(content, str) else "\n".join(
                    part["text"] for part in content if part["type"] == "text")
                texts = [base] if base else []
                for name, value in sections.items():
                    if seen_system:
                        texts.append(f'Removed system prompt section "{name}".' if value is None else
                                     f'Updated system prompt section "{name}":\n\n{value}')
                    elif value:
                        texts.append(value)
                content = "\n\n".join(texts)
            seen_system = True
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        for part in content:
            if part["type"] == "toolCall":
                tool = {"type": "tool", "callID": part["id"], "name": part["name"],
                        "input": part["arguments"]}
                calls[part["id"]] = tool
                message["parts"].append(tool)
            elif part["type"] == "thinking":
                message["parts"].append({"type": "reasoning", "text": part["thinking"]})
            elif part["type"] == "image":
                message["parts"].append({"type": "image", "mime": part["mimeType"],
                                         "source": "session.jsonl"})
            elif part["type"] == "text":
                message["parts"].append({"type": "text", "text": part["text"]})
        if role == "toolResult" and native.get("toolCallId") in calls:
            details = native.get("details") or {}
            result = details.get("kinex") or {}
            calls[native["toolCallId"]].update(
                output="\n".join(part["text"] for part in content if part["type"] == "text"),
                isError=bool(native.get("isError") or result.get("isError")),
                metadata=result.get("metadata") or {})
        if usage := native.get("usage"):
            # Pi input excludes cache reads/writes; kinex-eval input is the inclusive total.
            total = usage["input"] + usage["cacheRead"] + usage["cacheWrite"]
            projected = {"inputTokens": total, "outputTokens": usage["output"]}
            # Count session-reported values, including normalized zeros.
            for source, subset, coverage, denominator in (
                ("cacheRead", "cachedInputTokens", "cacheReportedInputTokens", projected["inputTokens"]),
                ("cacheWrite", "cacheWriteInputTokens", "cacheWriteReportedInputTokens", projected["inputTokens"]),
                ("reasoning", "reasoningOutputTokens", "reasoningReportedOutputTokens", projected["outputTokens"]),
            ):
                value = usage.get(source)
                known = type(value) is int and value >= 0
                projected[subset] = value if known else None
                projected[coverage] = denominator if known else None
            if isinstance(usage.get("cost"), dict):
                projected["cost_usd"] = usage["cost"].get("total")
            message["usage"] = projected
        for key in ("provider", "model", "stopReason", "errorMessage"):
            if key in native:
                message[key] = native[key]
        messages.append(message)
    return {"schema": "kinex-eval/kinex-trace/1", "source": "Pi native session",
            "usage_source": "pi-normalized", "cache_coverage": "normalized-values",
            "reasoning_coverage": "normalized-values",
            "info": header, "messages": messages}


def collect(data, output):
    sessions = list((Path(data) / "agent/sessions").rglob("*.jsonl"))
    if len(sessions) != 1:
        raise ValueError(f"Expected one fresh Kinex session, found {len(sessions)}")
    output = Path(output)
    shutil.copy2(sessions[0], output / "session.jsonl")
    events = Path(data) / "session-events.jsonl"
    if events.is_file():
        shutil.copy2(events, output / events.name)
    else:
        (output / events.name).unlink(missing_ok=True)
    rows = [json.loads(line) for line in sessions[0].read_text().splitlines() if line.strip()]
    (output / "trace.json").write_text(json.dumps(trace(rows), ensure_ascii=False) + "\n")


def trajectory(directory, model_name, version, *, successful_only=False):
    """Project Pi usage-bearing entries into Harbor's ATIF metrics on the host."""
    from harbor.models.trajectories.agent import Agent
    from harbor.models.trajectories.final_metrics import FinalMetrics
    from harbor.models.trajectories.metrics import Metrics
    from harbor.models.trajectories.step import Step
    from harbor.models.trajectories.trajectory import Trajectory

    from kinex_eval.usage import count, total

    rows = [json.loads(line) for line in (Path(directory) / "session.jsonl").read_text().splitlines()
            if line.strip()]
    header = next(row for row in rows if row.get("type") == "session")
    steps, seen = [], {}
    for row in rows:
        native = row.get("message", {}) if row.get("type") == "message" else row
        if successful_only and native.get("stopReason") in {"error", "aborted", "length"}:
            continue
        usage = native.get("usage")
        if not usage:
            continue
        inputs = total([count(usage.get(key)) for key in ("input", "cacheRead", "cacheWrite")])
        output = count(usage.get("output"))
        if native.get("stopReason") in {"error", "aborted"} and not (inputs or output):
            continue
        identifier = row["id"]
        if identifier in seen:
            if seen[identifier] != usage:
                raise ValueError("Conflicting usage for the same Pi session entry")
            continue
        seen[identifier] = usage
        steps.append(Step(step_id=len(steps) + 1, source="agent", message="",
                          model_name=native.get("model"),
                          extra={"native_entry_id": identifier, "native_entry_type": row["type"]},
                          metrics=Metrics(prompt_tokens=inputs, completion_tokens=output,
                              cached_tokens=count(usage.get("cacheRead")), extra={
                                  "cache_write_input_tokens": count(usage.get("cacheWrite")),
                                  "reasoning_output_tokens": count(usage.get("reasoning"))})))
    if not steps:
        return None
    metrics = [step.metrics for step in steps]
    return Trajectory(session_id=header["id"],
        agent=Agent(name="kinex", version=version or "unknown", model_name=model_name), steps=steps,
        notes="Usage-bearing native entries only; full interaction is in trace.json and session.jsonl. "
              "Pi normalized zero counters are preserved; see usage-audit.json.",
        final_metrics=FinalMetrics(
            total_prompt_tokens=total([metric.prompt_tokens for metric in metrics]),
            total_completion_tokens=total([metric.completion_tokens for metric in metrics]),
            total_cached_tokens=total([metric.cached_tokens for metric in metrics]),
            total_steps=len(steps), extra={
                "total_cache_write_input_tokens": total([metric.extra["cache_write_input_tokens"]
                                                        for metric in metrics]),
                "reasoning_output_tokens": total([metric.extra["reasoning_output_tokens"]
                                                   for metric in metrics])}))


if __name__ == "__main__":
    collect(*sys.argv[1:])
