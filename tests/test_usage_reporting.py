"""Accounting and reporting distinguish unknown measurements and interruptions."""

from rlebench2.activity import trace_activity
from rlebench2.agents.kinex import usage
from rlebench2.io import write_json
from rlebench2.report import summarize
from rlebench2.usage import codex_usage, native_usage, provider_usage


def test_usage_preserves_unknown_cache_and_reasoning_coverage():
    trace = {"messages": [{"usage": {"inputTokens": 100, "outputTokens": 20,
             "cachedInputTokens": 80, "cacheWriteInputTokens": 0,
             "cacheReportedInputTokens": 100, "reasoningOutputTokens": 7,
             "reasoningReportedOutputTokens": 20}}]}
    result = native_usage(trace)
    assert result["cache_hit_rate"] == .8
    assert result["cache_write_input_tokens"] == 0
    assert result["reasoning_output_tokens"] == 7
    assert result["output_tokens"] == 20
    assert usage(trace)["n_cache_tokens"] == 80
    trace["messages"].append({"usage": {"inputTokens": 50, "outputTokens": 10}})
    partial = native_usage(trace)
    assert partial["input_tokens"] == 150 and partial["output_tokens"] == 30
    assert partial["known_cached_input_tokens"] == 80
    assert partial["cached_input_tokens"] is partial["cache_hit_rate"] is None
    assert partial["cache_write_input_tokens"] is partial["reasoning_output_tokens"] is None
    assert partial["response_count"] is None  # Messages may combine retries.


def test_provider_usage_deduplicates_responses_and_does_not_add_reasoning():
    response = {"id": "r1", "usage": {"input_tokens": 100, "output_tokens": 25,
                "input_tokens_details": {"cached_tokens": 75, "cache_write_tokens": 0},
                "output_tokens_details": {"reasoning_tokens": 10}}}
    event = {"event": "response.completed", "response": response}
    result = provider_usage([event, event, {"event": "request.sent"}])
    assert result["response_count"] == 1 and result["response_ids_complete"]
    assert result["input_tokens"] == 100 and result["output_tokens"] == 25
    assert result["reasoning_output_tokens"] == 10
    assert result["uncached_input_tokens"] == 25
    assert result["cost_usd"] is None


def test_activity_separates_nested_tools_rpc_attempts_and_missing_instrumentation():
    top = {"type": "tool", "callID": "model-call", "name": "controller"}
    old = trace_activity({"messages": [{"parts": [top]}]})
    assert old["model_tool_calls"] == 1
    assert old["python_tool_invocations"] is old["python_device_rpc_attempts"] is None
    top["metadata"] = {"pythonCalls": [
        {"callID": "parent", "parentCallID": "model-call", "source": {"origin": "workspace"},
         "deviceCalls": {"attempts": {"read": 2, "write": 3}, "errors": 1}},
        {"callID": "child", "parentCallID": "parent", "source": {"origin": "builtin"},
         "deviceCalls": {"attempts": {"read": 4, "stop": 1}, "errors": 0}}]}
    result = trace_activity({"messages": [{"parts": [top, top]}]})
    assert result["model_tool_calls"] == 1
    assert result["python_tool_invocations"] == 2
    assert result["nested_python_tool_invocations"] == 1
    assert result["python_tool_invocations_by_origin"] == {"workspace": 1, "builtin": 1, "global": 0}
    assert result["python_device_rpc_attempts"] == {"read": 6, "write": 3, "stop": 1}


def test_codex_counts_unique_response_usage_not_cumulative_token_events():
    row = {"type": "token_usage_record", "payload": {"response_id": "response1", "usage": {
        "input_tokens": 100, "output_tokens": 8, "cached_input_tokens": 75,
        "cache_write_input_tokens": 0, "reasoning_output_tokens": 3},
        "thread_token_usage": {"input_tokens": 999999}}}
    cumulative = {"type": "event_msg", "payload": {"type": "token_count",
        "info": {"total_token_usage": {"input_tokens": 999999}}}}
    result = codex_usage([row, cumulative, row])
    assert result["response_count"] == 1
    assert result["input_tokens"] == 100
    assert result["cached_input_tokens"] == 75
    assert result["output_tokens"] == 8 and result["reasoning_output_tokens"] == 3
    assert result["cache_write_input_tokens"] == 0


def test_report_keeps_valid_native_failure_separate_from_quota_interruption(tmp_path):
    trial = tmp_path / "job/trial"
    write_json(trial / "result.json", {
        "trial_name": "test", "task_name": "task", "agent_info": {"name": "kinex"},
        "step_results": [{"step_name": "episode_01", "agent_result": {},
            "agent_execution": {"started_at": "2026-01-01T00:00:00+00:00",
                                "finished_at": "2026-01-01T00:00:10+00:00"},
            "exception_info": {"exception_type": "RuntimeError",
                               "exception_message": "Kinex exited 1; inspect kinex.log"}}]})
    step = trial / "steps/episode_01"
    write_json(step / "verifier/episode.json", {"episode": 1, "planned_episodes": 1,
        "valid": True, "success": False, "reason": "stopped", "steps": 4736})
    (step / "agent").mkdir()
    (step / "agent/kinex.log").write_text(
        'error: openai request failed (429): {"error":{"type":"usage_limit_reached"}}\n')
    report = summarize(tmp_path / "job")
    episode = report["trials"][0]["episodes"][0]
    assert episode["evidence_valid"] and not episode["valid"]
    assert episode["native"]["success"] is False
    assert episode["execution"] == {"status": "interrupted", "reason": "provider_usage_limit"}
    assert episode["failure_attribution"]["physical_cause"] is None
    assert episode["usage"]["n_cache_tokens"] is None
    curve = report["learning_curve"][0]
    assert curve["success_rate"] is None
    assert curve["native_success_rate"] == 0
    assert curve["native_denominator_count"] == curve["observed"] == 1
    write_json(tmp_path / "job/invalid/result.json", {
        "trial_name": "invalid", "task_name": "task", "agent_info": {"name": "kinex"},
        "step_results": [{"step_name": "episode_01", "agent_result": {}}]})
    write_json(tmp_path / "job/invalid/steps/episode_01/verifier/episode.json", {
        "episode": 1, "planned_episodes": 1, "valid": False, "success": None})
    curve = summarize(tmp_path / "job")["learning_curve"][0]
    assert curve["observed"] == 2
    assert curve["native_denominator_count"] == 1
    assert curve["native_success_rate"] == 0


def test_pi_trace_preserves_usage_tools_and_compaction_without_double_counting():
    from rlebench2.agents.kinex_trace import trace

    native_usage_record = {"input": 10, "output": 7, "cacheRead": 20, "cacheWrite": 5}
    rows = [{"type": "session", "id": "fresh"},
            {"type": "message", "id": "a", "message": {"role": "assistant",
                "content": [{"type": "toolCall", "id": "call", "name": "probe", "arguments": {}}],
                "usage": native_usage_record}},
            {"type": "message", "id": "b", "message": {"role": "toolResult", "toolCallId": "call",
                "content": [{"type": "text", "text": "result"}],
                "details": {"kinex": {"isError": True, "metadata": {"source": "fixture"}}}}},
            {"type": "custom_message", "id": "c", "customType": "kinex-context", "content": "robot facts"},
            {"type": "compaction", "id": "d", "summary": "summary", "usage": native_usage_record}]
    projected = trace(rows)
    assert projected["info"]["id"] == "fresh"
    tool = projected["messages"][0]["parts"][0]
    assert tool["output"] == "result" and tool["isError"]
    assert tool["metadata"] == {"source": "fixture"}
    assert projected["messages"][2]["context"] and projected["messages"][3]["context"]
    counts = native_usage(projected)
    assert counts["input_tokens"] == 70 and counts["output_tokens"] == 14
    assert counts["cached_input_tokens"] == 40 and counts["cache_write_input_tokens"] == 10
    assert counts["reasoning_output_tokens"] is None
    assert trace_activity(projected)["model_tool_calls"] == 1
