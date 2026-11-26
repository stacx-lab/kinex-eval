"""Count recorded call layers without equating model calls, RPCs, and physics."""

import json
from collections import Counter
from pathlib import Path


def trace_activity(trace):
    tools, python_calls, instrumented = {}, {}, 0
    for message in trace.get("messages", []):
        for index, part in enumerate(message.get("parts", [])):
            if part.get("type") != "tool":
                continue
            identifier = part.get("callID") or f"{message.get('id')}:{index}"
            tools[identifier] = part
    for part in tools.values():
        calls = (part.get("metadata") or {}).get("pythonCalls")
        if not isinstance(calls, list):
            continue
        instrumented += 1
        for call in calls:
            python_calls[call["callID"]] = call
    origins = Counter(call["source"]["origin"] for call in python_calls.values())
    rpc = [call.get("deviceCalls") for call in python_calls.values()]
    rpc_complete = bool(instrumented) and all(isinstance(item, dict) for item in rpc)
    attempts = Counter()
    if rpc_complete:
        for item in rpc:
            attempts.update(item["attempts"])
    return {"schema": "kinex-eval/call-activity/1", "source": "Kinex native trace",
            "model_tool_calls": len(tools),
            "model_tool_calls_by_name": dict(Counter(p.get("name") for p in tools.values())),
            "python_instrumented_model_tool_calls": instrumented if instrumented else None,
            "python_tool_invocations": len(python_calls) if instrumented else None,
            "nested_python_tool_invocations": sum(call.get("parentCallID") in python_calls
                for call in python_calls.values()) if instrumented else None,
            "python_tool_invocations_by_origin": {origin: origins[origin]
                for origin in ("builtin", "workspace", "global")} if instrumented else None,
            "python_device_rpc_attempts": {action: attempts[action]
                for action in ("read", "write", "stop")} if rpc_complete else None,
            "python_device_rpc_attempts_by_action": dict(attempts) if rpc_complete else None,
            "python_device_rpc_errors": sum(item["errors"] for item in rpc)
                if rpc_complete else None,
            "python_scope": "Recorded instrumented Python invocations only; other paths and automatic fatal stops are not counted."}


def load_activity(directory):
    directory = Path(directory)
    trace = directory / "trace.json"
    if trace.is_file():
        return trace_activity(json.loads(trace.read_text()))
    calls, sessions = {}, sorted((directory / "sessions").rglob("*.jsonl"))
    for path in sessions:
        for line in path.read_text().splitlines():
            row = json.loads(line)
            part = row.get("payload") or {}
            if row.get("type") == "response_item" and part.get("type") in {
                    "function_call", "custom_tool_call"}:
                calls[part["call_id"]] = part.get("name")
            if row.get("type") == "assistant":
                for part in (row.get("message") or {}).get("content", []):
                    if isinstance(part, dict) and part.get("type") == "tool_use":
                        calls[part["id"]] = part.get("name")
    if not sessions:
        return None
    source = "Claude Code" if (directory / "claude-code.txt").is_file() else "Codex"
    return {"schema": "kinex-eval/call-activity/1", "source": source + " native sessions",
            "model_tool_calls": len(calls), "model_tool_calls_by_name": dict(Counter(calls.values())),
            "python_instrumented_model_tool_calls": None, "python_tool_invocations": None,
            "nested_python_tool_invocations": None, "python_tool_invocations_by_origin": None,
            "python_device_rpc_attempts": None, "python_device_rpc_attempts_by_action": None,
            "python_device_rpc_errors": None}
