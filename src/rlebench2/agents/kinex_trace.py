"""Preserve Pi session evidence and project it into RLE's reporting trace."""

import json
import shutil
import sys
from pathlib import Path


def trace(rows):
    header = next(row for row in rows if row.get("type") == "session")
    messages, calls = [], {}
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
            # Pi input excludes cache reads/writes; RLE input is the inclusive total.
            total = usage["input"] + usage["cacheRead"] + usage["cacheWrite"]
            message["usage"] = {"inputTokens": total, "outputTokens": usage["output"],
                                "cachedInputTokens": usage["cacheRead"],
                                "cacheWriteInputTokens": usage["cacheWrite"],
                                "cacheReportedInputTokens": total,
                                "cacheWriteReportedInputTokens": total}
        for key in ("provider", "model", "stopReason", "errorMessage"):
            if key in native:
                message[key] = native[key]
        messages.append(message)
    return {"schema": "rlebench/kinex-trace/1", "source": "Pi native session",
            "info": header, "messages": messages}


def collect(data, output):
    sessions = list((Path(data) / "agent/sessions").rglob("*.jsonl"))
    if len(sessions) != 1:
        raise ValueError(f"Expected one fresh Kinex session, found {len(sessions)}")
    output = Path(output)
    shutil.copy2(sessions[0], output / "session.jsonl")
    rows = [json.loads(line) for line in sessions[0].read_text().splitlines() if line.strip()]
    (output / "trace.json").write_text(json.dumps(trace(rows), ensure_ascii=False) + "\n")


if __name__ == "__main__":
    collect(*sys.argv[1:])
