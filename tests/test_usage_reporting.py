"""Accounting and reporting distinguish unknown measurements and interruptions."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from harbor.models.agent.context import AgentContext

from kinex_eval.activity import trace_activity
from kinex_eval.agent_adapters.codex import CodexAgent
from kinex_eval.io import write_json
from kinex_eval.report import summarize
from kinex_eval.usage import (
    audit_usage,
    audited_usage,
    codex_usage,
    load_usage,
    native_usage,
    provider_usage,
    require_complete_usage,
)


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
    trace["messages"].append({"usage": {"inputTokens": 50, "outputTokens": 10}})
    partial = native_usage(trace)
    assert partial["input_tokens"] == 150 and partial["output_tokens"] == 30
    assert partial["known_cached_input_tokens"] == 80
    assert partial["cached_input_tokens"] is partial["cache_hit_rate"] is None
    assert partial["cache_write_input_tokens"] is partial["reasoning_output_tokens"] is None
    assert partial["response_count"] is None  # Messages may combine retries.
    trace["messages"].append({"usage": {"inputTokens": None, "outputTokens": None}})
    incomplete = native_usage(trace)
    assert incomplete["input_tokens"] is incomplete["output_tokens"] is None
    assert incomplete["known_input_tokens"] == 150
    assert incomplete["known_output_tokens"] == 30
    assert incomplete["reported_responses"]["input_tokens"] == 2
    assert incomplete["usage_message_count"] == 3


def test_request_cost_uses_fresh_cache_and_context_tiers_once():
    from kinex_eval.pricing import estimate_usage, validate_pricing

    pricing = {"model": "openai/test", "service_tier": "default", "as_of": "2026-11-18",
               "source": "https://example.org/fixture-only", "tiers": [
                   {"above_input_tokens": 0, "input": 10, "cache_read": 1, "cache_write": 12, "output": 50},
                   {"above_input_tokens": 100, "input": 20, "cache_read": 2, "cache_write": 24, "output": 75}]}
    usage = {"audit_complete": True, "usage_records": [
        {"input_tokens": 100, "cached_input_tokens": 60, "cache_write_input_tokens": 10,
         "output_tokens": 20, "reasoning_output_tokens": 15, "model": "test"},
        {"input_tokens": 101, "cached_input_tokens": 60, "cache_write_input_tokens": 10,
         "output_tokens": 20, "reasoning_output_tokens": 15, "model": "test"}]}
    cost = estimate_usage(usage, pricing)
    assert cost["complete"] and cost["kind"] == "api_equivalent_estimate"
    assert cost["cost_usd"] == pytest.approx((300 + 60 + 120 + 1000 + 620 + 120 + 240 + 1500) / 1e6)
    assert [r["tier_above_input_tokens"] for r in cost["records"]] == [0, 100]
    usage["usage_records"][1]["cache_write_input_tokens"] = None
    partial = estimate_usage(usage, pricing)
    assert partial["cost_usd"] is None and partial["known_cost_usd"] == pytest.approx(.00148)
    usage["usage_records"][1]["cache_write_input_tokens"] = 10
    usage["usage_records"][1]["model"] = "different-model"
    assert estimate_usage(usage, pricing)["records"][1]["error"] == "unpriced_response_model"
    with pytest.raises(ValueError, match="service tier"):
        validate_pricing(pricing, "openai/test", "priority")


def test_kinex_seals_raw_request_cost_into_harbor_context_and_report(tmp_path):
    from kinex_eval.agent_adapters.kinex.adapter import KinexAgent
    from kinex_eval.agent_adapters.kinex.trace import collect

    data, output = tmp_path / "data", tmp_path / "agent"
    session = data / "agent/sessions/fresh/session.jsonl"
    session.parent.mkdir(parents=True)
    output.mkdir()
    session.write_text("\n".join(json.dumps(row) for row in [
        {"type": "session", "id": "fresh"},
        {"type": "message", "id": "a", "message": {"role": "assistant", "content": [],
         "usage": {"input": 10, "output": 5, "cacheRead": 20, "cacheWrite": 0, "reasoning": 2}}}
    ]) + "\n")
    events = [{"event": "audit.started", "accounting": "reported-responses"},
              {"event": "request.started", "attempt_id": "a"},
              {"event": "response.completed", "attempt_id": "a", "usage_source": "provider-raw",
               "response": {"id": "r1", "model": "test", "service_tier": "default", "usage": {
                   "input_tokens": 30, "output_tokens": 5,
                   "input_tokens_details": {"cached_tokens": 20, "cache_write_tokens": 0},
                   "output_tokens_details": {"reasoning_tokens": 2}}}},
              {"event": "request.started", "attempt_id": "unreported-failure"},
              {"event": "request.failed", "attempt_id": "unreported-failure"}]
    (data / "provider-requests.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
    collect(data, output)
    pricing = {"model": "openai/test", "service_tier": "default", "as_of": "2026-11-18",
               "source": "https://example.org/fixture-only", "tiers": [{"above_input_tokens": 0,
                   "input": 10, "cache_read": 1, "cache_write": 12, "output": 50}]}
    context = AgentContext()
    KinexAgent(output, model_name="openai/test", pricing=pricing).populate_context_post_run(context)
    sealed = load_usage(output)
    cost = json.loads((output / "cost-audit.json").read_text())
    assert cost["cost_usd"] == context.cost_usd == pytest.approx(.00037)
    assert cost["complete"] and cost["unestimated_attempts"] == ["unreported-failure"]
    assert cost["pricing"] == pricing and cost["records"][0]["response_id"] == "r1"
    assert sealed["total_tokens"] == 35 and sealed["audit_complete"]


def test_openrua_macro_average_requires_all_tasks_and_unique_episode_keys():
    from kinex_eval.openrua_report import USAGE_FIELDS, summarize_openrua
    from kinex_eval.task_harness.openrua import DIMENSIONS

    rows = []
    for dimension, count in DIMENSIONS.items():
        for task in range(count):
            for seed in range(3):
                for slot in range(2):
                    rows.append({"evaluation": {"protocol": "openrua-v1", "dimension": dimension,
                                 "task_id": f"{dimension}-{task}", "trial_seed": seed, "layout_slot": slot},
                                 "evidence_valid": True, "score": 100 if dimension == "generalization" else 0,
                                 "success": dimension == "generalization",
                                 "native_task": f"{dimension}-{task}",
                                 "initialization": {"effective_layout": seed * 2 + slot},
                                 "execution": {"status": "finished", "reason": None},
                                 "usage": {field: 1 for field in USAGE_FIELDS},
                                 "usage_details": {"accounting": "successful-responses", "audit_complete": True,
                                     "response_ids_complete": True, "input_tokens": 1, "output_tokens": 1,
                                     "cached_input_tokens": 0, "cache_write_input_tokens": 0,
                                     "fresh_input_tokens": 1, "reasoning_output_tokens": 0,
                                     "session_complete": True, "cost_usd": 1, "cost": {"complete": True}}})
    def result():
        return summarize_openrua([{"agent": {"name": "kinex"}, "episodes": rows}])[0]
    assert result()["complete"] and result()["score"] == result()["sr"] == 20
    rows[0]["usage_details"]["audit_complete"] = False
    assert not result()["complete"] and result()["resources"] is None
    rows[0]["usage_details"]["audit_complete"] = True
    rows[0]["initialization"]["effective_layout"] = 1
    assert not result()["complete"]
    rows[0]["initialization"]["effective_layout"] = 0
    rows[0]["execution"] = {"status": "interrupted", "reason": "agent_timeout"}
    assert not result()["complete"]
    rows[0]["execution"]["reason"] = "provider_rate_limit"
    assert not result()["complete"] and result()["score"] is None

    assert result()["resources"] is None
    discarded = {**rows[0], "usage": {field: 999 for field in USAGE_FIELDS}}
    rows[0]["execution"] = {"status": "finished", "reason": None}
    rows.append(discarded)
    assert result()["complete"] and result()["excluded_sessions"] == 1
    assert result()["resources"]["n_total_tokens"]["total"] == 252
    assert "known_total" not in json.dumps(result())
    rows.pop()
    rows.append(rows[0])
    assert not result()["complete"]
    rows.pop()
    rows.pop()
    assert not result()["complete"] and result()["score"] is None


def test_successful_response_accounting_excludes_returned_failure_usage(tmp_path):
    from kinex_eval.agent_adapters.kinex.adapter import KinexAgent

    raw = {"input_tokens": 30, "output_tokens": 5,
           "input_tokens_details": {"cached_tokens": 20, "cache_write_tokens": 0},
           "output_tokens_details": {"reasoning_tokens": 2}}
    events = [{"event": "audit.started", "accounting": "successful-responses"}]
    rows = [{"type": "session", "id": "fresh"}]
    for attempt, status in (("failed", "failed"), ("ok", "completed")):
        events.extend([{"event": "request.started", "attempt_id": attempt},
                       {"event": f"response.{status}", "attempt_id": attempt,
                        "usage_source": "provider-raw", "response": {
                            "id": attempt, "model": "test", "usage": raw}}])
        rows.append({"type": "message", "id": attempt, "message": {
            "role": "assistant", "stopReason": "error" if status == "failed" else "stop",
            "usage": {"input": 10, "cacheRead": 20, "cacheWrite": 0, "output": 5, "reasoning": 2}}})
    # Missing session completion is not a usable partial total.
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(audited_usage(events))
    events.append({"event": "session.completed"})
    (tmp_path / "provider-requests.jsonl").write_text("\n".join(map(json.dumps, events)))
    (tmp_path / "session.jsonl").write_text("\n".join(map(json.dumps, rows)))
    pricing = {"model": "openai/test", "service_tier": "default", "as_of": "2026-11-18",
               "source": "https://example.org/fixture-only", "tiers": [{"above_input_tokens": 0,
                    "input": 10, "cache_read": 1, "cache_write": 12, "output": 50}]}
    context = AgentContext()
    values = KinexAgent(tmp_path, model_name="openai/test", pricing=pricing, transport="sse",
                        strict_usage=True, usage_accounting="successful-responses").populate_context_post_run(context)
    require_complete_usage(values)
    assert values["excluded_failed_attempts"] == ["failed"]
    assert values["total_tokens"] == 35 and values["harbor_mismatches"] == {}
    assert context.n_input_tokens == 30 and context.cost_usd == pytest.approx(.00037)
    assert values["cost"]["excluded_failed_attempts"] == ["failed"]
    assert [r["response_id"] for r in values["cost"]["records"]] == ["ok"]
    events.append({"event": "request.started", "attempt_id": "lost"})
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(audited_usage(events))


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
    response["usage"]["input_tokens_details"] = {"cached_tokens": 0, "cache_write_tokens": 0}
    response["usage"]["output_tokens_details"] = {"reasoning_tokens": 0}
    zero = provider_usage([event])
    assert zero["cached_input_tokens"] == zero["reasoning_output_tokens"] == 0
    assert zero["cache_reported_input_tokens"] == 100
    assert zero["reasoning_reported_output_tokens"] == 25


@pytest.mark.parametrize("status,blocked", [(401, True), (403, True), (429, False), (503, False)])
def test_usage_seals_unrecovered_auth_failure_without_counting_rejected_request(status, blocked):
    events = [{"event": "audit.started", "accounting": "successful-responses"},
              {"event": "request.started", "attempt_id": "failure"},
              {"event": "request.rejected", "attempt_id": "failure", "status": status}]
    result = audited_usage(events)
    assert result["authorization_failed"] is blocked
    assert result["excluded_failed_attempts"] == ["failure"] and not result["usage_records"]
    assert result["total_tokens"] is None and not result["audit_complete"]
    events.append({"event": "session.completed"})
    assert not audited_usage(events)["authorization_failed"]


@pytest.mark.parametrize("cache_write", [0, 30, None])
def test_raw_sse_audit_preserves_bytes_zero_usage_and_http_attempts(tmp_path, cache_write):
    node = shutil.which("node")
    if not node:
        pytest.skip("requires Node")
    module = Path(__file__).resolve().parents[1] / "src/kinex_eval/agent_adapters/kinex/run.mjs"
    script = r'''
import assert from 'node:assert/strict';
import { auditFetch } from MODULE;
const events = [{event: 'audit.started'}], attempts = [];
const raw = {type: 'response.completed', response: {id: 'r1', status: 'completed', usage: {
  input_tokens: 100, output_tokens: 8, input_tokens_details: {cached_tokens: 0, cache_write_tokens: 0},
  output_tokens_details: {reasoning_tokens: 0}}}};
const cacheWrite = CACHE_WRITE;
if (cacheWrite === null) delete raw.response.usage.input_tokens_details.cache_write_tokens;
else raw.response.usage.input_tokens_details.cache_write_tokens = cacheWrite;
const text = 'data: '+JSON.stringify({type: 'response.created', response: {id: 'r1'}})+'\r\n\r\n'
  + 'data: '+JSON.stringify(raw)+'\r\n\r\ndata: [DONE]\r\n\r\n';
const bytes = new TextEncoder().encode(text);
const fetch = auditFetch(async () => new Response(new ReadableStream({start(controller) {
  for (let i=0; i<bytes.length; i+=7) controller.enqueue(bytes.slice(i,i+7));
  controller.close();
}})), async event => events.push(event), 'request', attempts);
assert.equal(await (await fetch('http://fixture')).text(), text);
assert.equal(attempts[0].terminal, cacheWrite !== null);
const reject = auditFetch(async () => new Response('', {status: 429}),
  async event => events.push(event), 'retry-request', attempts);
await reject('http://fixture');
assert.equal(attempts[1].rejected, true);
console.log(JSON.stringify(events));
'''.replace("MODULE", json.dumps(module.as_uri())).replace("CACHE_WRITE", json.dumps(cache_write))
    result = subprocess.run([node, "--input-type=module", "-e", script],
                            check=True, text=True, capture_output=True)
    events = json.loads(result.stdout)
    values = audited_usage(events)
    if cache_write is None:
        with pytest.raises(RuntimeError, match="incomplete"):
            require_complete_usage(values)
        assert values["fresh_input_tokens"] is None
    else:
        require_complete_usage(values)
        assert values["fresh_input_tokens"] == 100 - cache_write
    assert values["cache_write_input_tokens"] == cache_write
    assert values["request_attempts"] == 2 and values["rejected_attempts"] == 1
    assert values["input_tokens"] == 100 and values["cached_input_tokens"] == 0
    assert values["reasoning_output_tokens"] == 0
    # Coverage audit uses raw evidence, including explicit zero counters.
    (tmp_path / "provider-requests.jsonl").write_text(
        "\n".join(json.dumps(e) for e in events))
    (tmp_path / "trace.json").write_text(json.dumps({"messages": []}))
    assert audit_usage(tmp_path) == values


def test_raw_usage_gate_rejects_unresolved_retries_and_missing_terminal_usage():
    terminal = {"event": "response.completed", "attempt_id": "ok", "usage_source": "provider-raw",
                "response": {"id": "r1", "usage": {"input_tokens": 10, "output_tokens": 2,
                    "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
                    "output_tokens_details": {"reasoning_tokens": 0}}}}
    events = [{"event": "request.started", "attempt_id": "ok"}, terminal, terminal]
    values = audited_usage(events)
    require_complete_usage(values)
    assert values["response_count"] == 1 and values["input_tokens"] == 10
    events.append({"event": "request.started", "attempt_id": "dropped"})
    partial = audited_usage(events)
    assert partial["input_tokens"] is None and partial["cache_hit_rate"] is None
    assert partial["known_input_tokens"] == 10
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(audited_usage(events))
    events.append({"event": "response.failed", "attempt_id": "dropped",
                   "usage_source": "provider-raw", "response": {"id": "r2", "usage": None}})
    values = audited_usage(events)
    assert values["input_tokens"] is None and values["known_input_tokens"] == 10
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(values)


def test_reported_usage_excludes_failed_requests_but_keeps_returned_usage():
    terminal = {"event": "response.completed", "attempt_id": "ok", "usage_source": "provider-raw",
                "response": {"id": "r1", "usage": {"input_tokens": 10, "output_tokens": 2,
                    "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
                    "output_tokens_details": {"reasoning_tokens": 0}}}}
    events = [{"event": "audit.started", "accounting": "reported-responses"},
              {"event": "request.started", "attempt_id": "ok"}, terminal, terminal,
              {"event": "request.started", "attempt_id": "failed"},
              {"event": "request.unresolved", "attempt_id": "failed", "status": 500},
              {"event": "request.failed", "attempt_id": "failed"}]
    values = audited_usage(events)
    require_complete_usage(values)
    assert values["input_tokens"] == 10 and values["output_tokens"] == 2
    assert values["request_attempts"] == 2 and values["unresolved_attempts"] == []
    assert values["accounting"] == "reported-responses"
    # SSE failures without usage are also excluded.
    events.append({"event": "response.failed", "attempt_id": "failed",
                   "usage_source": "provider-raw", "response": {"id": "r2", "usage": None}})
    assert audited_usage(events) == values
    # An unsuccessful response that did report usage remains in the totals.
    events.extend([{"event": "request.started", "attempt_id": "reported-failure"},
                   {**terminal, "event": "response.failed", "attempt_id": "reported-failure",
                    "response": {**terminal["response"], "id": "r3"}}])
    values = audited_usage(events)
    require_complete_usage(values)
    assert values["input_tokens"] == 20 and values["output_tokens"] == 4


def test_codex_gate_accepts_recovered_errors_but_rejects_failed_turns_and_mismatched_usage(tmp_path):
    values = {"input_tokens": 100, "cached_input_tokens": 80, "output_tokens": 8,
              "reasoning_output_tokens": 0, "cache_write_input_tokens": 0}
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    row = {"type": "token_usage_record", "payload": {"response_id": "r1", "usage": values}}
    (sessions / "session.jsonl").write_text(json.dumps(row) + "\n")
    output = tmp_path / "codex.txt"
    terminal = json.dumps({"type": "turn.completed", "usage": values}) + "\n"
    output.write_text(terminal)
    require_complete_usage(audit_usage(tmp_path))
    output.write_text(json.dumps({"type": "error", "message": "stream disconnected"}) + "\n" + terminal)
    recovered = audit_usage(tmp_path)
    assert recovered["accounting"] == "reported-responses"
    assert recovered["input_tokens"] == 100 and recovered["response_count"] == 1
    require_complete_usage(recovered)
    output.write_text(terminal + json.dumps({"type": "turn.failed", "error": {"message": "capacity"}}))
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(audit_usage(tmp_path))
    output.write_text(json.dumps({"type": "turn.completed", "usage": {
        **values, "cache_write_input_tokens": 1}}))
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(audit_usage(tmp_path))
    output.write_text(json.dumps({"type": "turn.completed", "usage": {**values, "input_tokens": 101}}))
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(audit_usage(tmp_path))


def test_any_provider_excludes_unreported_failures_and_keeps_reported_failed_usage():
    good = {"event": "response.completed", "response": {"id": "ok", "usage": {
        "input_tokens": 10, "output_tokens": 2,
        "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
        "output_tokens_details": {"reasoning_tokens": 0}}}}
    failed = {"event": "response.failed", "response": {"id": "failed", "usage": None}}
    result = provider_usage([failed, good])
    assert result["input_tokens"] == 10 and result["response_count"] == 1
    assert result["accounting"] == "reported-responses"
    failed['response']['usage'] = good['response']['usage']
    assert provider_usage([failed, good])["input_tokens"] == 20
    good['response']['usage'] = None
    assert provider_usage([failed, good])["input_tokens"] is None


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


def test_fresh_input_is_partial_when_write_coverage_is_missing():
    terminal = {"event": "response.completed", "response": {"id": "one", "usage": {
        "input_tokens": 10000, "output_tokens": 100,
        "input_tokens_details": {"cached_tokens": 6000, "cache_write_tokens": 3000}}}}
    full = provider_usage([terminal])
    assert full["fresh_input_tokens"] == 1000
    assert full["uncached_input_tokens"] == 4000
    assert full["total_tokens"] == 10100
    missing = {"event": "response.completed", "response": {"id": "two", "usage": {
        "input_tokens": 5000, "output_tokens": 20, "input_tokens_details": {"cached_tokens": 2000}}}}
    partial = provider_usage([terminal, missing])
    assert partial["input_tokens"] == 15000
    assert partial["fresh_input_tokens"] is partial["cache_write_input_tokens"] is None
    assert partial["known_fresh_input_tokens"] == 1000
    assert partial["known_cache_write_input_tokens"] == 3000
    assert not partial["input_breakdown_complete"]
    terminal["response"]["usage"]["input_tokens_details"]["cache_write_tokens"] = 5000
    with pytest.raises(ValueError, match="exceed"):
        provider_usage([terminal])


@pytest.mark.parametrize("cached", [0, 50])
def test_codex_metadata_and_report_preserve_four_token_categories(tmp_path, cached):
    trial = tmp_path / "job/trial"
    directory = trial / "steps/episode_01/agent"
    values = {"input_tokens": 100, "output_tokens": 8, "cached_input_tokens": cached,
              "cache_write_input_tokens": 30, "reasoning_output_tokens": 3}
    (directory / "sessions/2026/10/14").mkdir(parents=True)
    rows = [
        {"type": "response_item", "payload": {"type": "message", "role": "user",
            "content": [{"type": "input_text", "text": "fixture"}]}},
        {"type": "token_usage_record", "payload": {"response_id": "r1", "usage": values}},
        {"type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": values, "last_token_usage": values}}},
    ]
    (directory / "sessions/2026/10/14/session.jsonl").write_text("\n".join(json.dumps(row) for row in rows))
    (directory / "codex.txt").write_text(json.dumps({"type": "turn.completed", "usage": values}))
    context = AgentContext()
    CodexAgent(directory, model_name="openai/gpt-6-astra").populate_context_post_run(context)
    assert context.metadata["token_usage"]["fresh_input_tokens"] == 70 - cached
    assert json.loads((directory / "usage-audit.json").read_text()) == context.metadata["token_usage"]
    assert context.n_input_tokens == 100 and context.cost_usd is None
    require_complete_usage(load_usage(directory))
    # Reports read the sealed adapter record even when raw evidence is unavailable.
    (directory / "sessions/2026/10/14/session.jsonl").unlink()
    (directory / "codex.txt").write_text("not JSON")
    write_json(trial / "result.json", {"trial_name": "test", "task_name": "task",
        "agent_info": {"name": "codex"}, "step_results": [{"step_name": "episode_01"}]})
    episode = summarize(tmp_path / "job")["trials"][0]["episodes"][0]
    counts = episode["usage"]
    assert [counts[k] for k in ("n_fresh_input_tokens", "n_cache_read_tokens",
                               "n_cache_write_tokens", "n_output_tokens")] == [70 - cached, cached, 30, 8]


@pytest.mark.parametrize("linked", [False, True])
def test_codex_compaction_requires_identity_and_cumulative_reconciliation(tmp_path, linked):
    values = {"input_tokens": 100, "output_tokens": 8, "cached_input_tokens": 50,
              "cache_write_input_tokens": 30, "reasoning_output_tokens": 3}
    cumulative = {key: value * 2 for key, value in values.items()}
    records = [{"response_id": key, "usage": values, "turn_id": "turn1",
                "turn_token_usage": cumulative} for key in ("ordinary", "compaction")]
    rows = [
        {"type": "response_item", "payload": {"type": "message", "role": "user",
            "content": [{"type": "input_text", "text": "fixture"}]}},
        *[{"type": "token_usage_record", "payload": record} for record in records],
        {"type": "compacted", "payload": {"compaction_response_id": "compaction",
             "latest_token_usage_record": records[-1] if linked else {}}},
        {"type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": cumulative, "last_token_usage": values}}},
    ]
    session = tmp_path / "sessions/2026/10/14/session.jsonl"
    session.parent.mkdir(parents=True)
    session.write_text("\n".join(json.dumps(row) for row in rows))
    (tmp_path / "codex.txt").write_text(json.dumps({"type": "turn.completed", "usage": values}))
    context = AgentContext()
    CodexAgent(tmp_path, model_name="openai/gpt-6-astra").populate_context_post_run(context)
    usage = load_usage(tmp_path)
    assert context.n_input_tokens == 200
    assert usage["audit_complete"] == linked
    if linked:
        require_complete_usage(usage)
        assert usage["compaction_response_count"] == 1
    else:
        with pytest.raises(RuntimeError, match="incomplete"):
            require_complete_usage(usage)


@pytest.mark.parametrize("harbor_input", [None, 101])
def test_missing_or_conflicting_harbor_metrics_cannot_fall_back_to_raw_counters(tmp_path, harbor_input):
    values = {"input_tokens": 100, "output_tokens": 8, "cached_input_tokens": 50,
              "cache_write_input_tokens": 30, "reasoning_output_tokens": 3}
    session = tmp_path / "sessions/2026/10/14/session.jsonl"
    session.parent.mkdir(parents=True)
    rows = [{"type": "token_usage_record", "payload": {"response_id": "r1", "usage": values}}]
    if harbor_input is not None:
        rows.extend([
            {"type": "response_item", "payload": {"type": "message", "role": "user",
                "content": [{"type": "input_text", "text": "fixture"}]}},
            {"type": "event_msg", "payload": {"type": "token_count", "info": {
                "total_token_usage": {**values, "input_tokens": harbor_input}}}},
        ])
    session.write_text("\n".join(json.dumps(row) for row in rows))
    (tmp_path / "codex.txt").write_text(json.dumps({"type": "turn.completed", "usage": values}))
    assert load_usage(tmp_path) is None
    context = AgentContext()
    CodexAgent(tmp_path, model_name="openai/gpt-6-astra").populate_context_post_run(context)
    sealed = load_usage(tmp_path)
    assert context.n_input_tokens is None and sealed["known_input_tokens"] == 100
    assert sealed["harbor_mismatches"]["input_tokens"] == {"harbor": harbor_input, "native": 100}
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(sealed)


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


def test_independent_seeds_are_not_a_learning_curve_and_duplicates_are_not_scored(tmp_path):
    for seed, success in enumerate((True, False)):
        trial = tmp_path / f"trial-{seed}"
        write_json(trial / "result.json", {
            "trial_name": trial.name, "task_name": f"task-seed-{seed}", "agent_info": {"name": "kinex"},
            "step_results": [{"step_name": "episode_01", "agent_result": {}}]})
        write_json(trial / "steps/episode_01/verifier/episode.json", {
            "episode": 1, "planned_episodes": 1, "valid": True, "success": success,
            "protocol": "independent-evaluation-v1", "task_id": "robocasa/close-fridge", "seed": seed})
    report = summarize(tmp_path)
    assert report["learning_curve"] == []
    result = report["independent_evaluation"][0]
    assert result["observed"] == result["valid"] == 2
    assert result["distinct_tasks"] == 1 and result["success_rate"] == .5
    shutil.copytree(tmp_path / "trial-0", tmp_path / "duplicate")
    result = summarize(tmp_path)["independent_evaluation"][0]
    assert result["duplicate_task_seeds"] and result["success_rate"] is None


def test_pi_trace_renders_system_sections_and_later_updates():
    from kinex_eval.agent_adapters.kinex.trace import trace

    native = [
        {"role": "system", "content": "", "sections": {"preamble": "Welcome", "kinex": "Read profiles."}},
        {"role": "user", "content": "Move the block."},
        {"role": "system", "content": [{"type": "text", "text": "Tools changed."}],
         "sections": {"kinex": "Verify arrival.", "preamble": None}},
        {"role": "system", "content": "Plain system message"},
    ]
    rows = [{"type": "session", "id": "session"}] + [
        {"type": "message", "id": str(i), "message": message} for i, message in enumerate(native)]
    assert [m["parts"] for m in trace(rows)["messages"]] == [
        [{"type": "text", "text": "Welcome\n\nRead profiles."}],
        [{"type": "text", "text": "Move the block."}],
        [{"type": "text", "text": 'Tools changed.\n\nUpdated system prompt section "kinex":\n\nVerify arrival.'
                                  '\n\nRemoved system prompt section "preamble".'}],
        [{"type": "text", "text": "Plain system message"}],
    ]


def test_pi_trace_preserves_usage_tools_and_compaction_without_double_counting():
    from kinex_eval.agent_adapters.kinex.trace import trace

    native_usage_record = {"input": 10, "output": 7, "cacheRead": 20, "cacheWrite": 5, "reasoning": 3}
    metadata = {"pythonCalls": [
        {"callID": "parent", "parentCallID": "call", "source": {"origin": "workspace"},
         "deviceCalls": {"attempts": {"read": 2}, "errors": 0}},
        {"callID": "child", "parentCallID": "parent", "source": {"origin": "builtin"},
         "deviceCalls": {"attempts": {"write": 3}, "errors": 0}}]}
    rows = [{"type": "session", "id": "fresh"},
            {"type": "message", "id": "a", "message": {"role": "assistant",
                "content": [{"type": "toolCall", "id": "call", "name": "probe", "arguments": {}}],
                "usage": native_usage_record}},
            {"type": "message", "id": "b", "message": {"role": "toolResult", "toolCallId": "call",
                "content": [{"type": "text", "text": "result"}],
                "details": {"kinex": {"isError": True, "metadata": metadata}}}},
            {"type": "custom_message", "id": "c", "customType": "kinex-context", "content": "robot facts"},
            {"type": "compaction", "id": "d", "summary": "summary", "usage": native_usage_record}]
    projected = trace(rows)
    assert projected["info"]["id"] == "fresh"
    tool = projected["messages"][0]["parts"][0]
    assert tool["output"] == "result" and tool["isError"]
    assert tool["metadata"] == metadata
    assert projected["messages"][2]["context"] and projected["messages"][3]["context"]
    counts = native_usage(projected)
    assert counts["input_tokens"] == 70 and counts["output_tokens"] == 14
    assert counts["cached_input_tokens"] == 40 and counts["cache_write_input_tokens"] == 10
    assert counts["reasoning_output_tokens"] == 6
    assert counts["reasoning_reported_output_tokens"] == 14
    activity = trace_activity(projected)
    assert activity["model_tool_calls"] == 1
    assert activity["python_tool_invocations"] == 2
    assert activity["nested_python_tool_invocations"] == 1
    assert activity["python_device_rpc_attempts"] == {"read": 2, "write": 3, "stop": 0}


@pytest.mark.parametrize("inputs,output", [(35, 7), (0, 0)])
def test_pi_normalized_zero_breakdowns_preserve_numeric_coverage(inputs, output):
    from kinex_eval.agent_adapters.kinex.trace import trace

    rows = [{"type": "session", "id": "fresh"},
            {"type": "message", "id": "a", "message": {"role": "assistant", "content": [],
                "usage": {"input": inputs, "output": output, "cacheRead": 0, "cacheWrite": 0, "reasoning": 0}}}]
    projected = trace(rows)
    values = native_usage(projected)
    assert values["input_tokens"] == inputs and values["output_tokens"] == output
    assert values["cached_input_tokens"] == values["cache_write_input_tokens"] == 0
    assert values["cache_reported_input_tokens"] == values["cache_write_reported_input_tokens"] == inputs
    assert values["reasoning_output_tokens"] == 0
    assert values["reasoning_reported_output_tokens"] == output
    assert values["fresh_input_tokens"] == inputs and values["input_breakdown_complete"]
    assert values["cache_coverage"] == values["reasoning_coverage"] == "normalized-values"
    # An absent counter remains distinct from a recorded zero.
    del rows[1]["message"]["usage"]["reasoning"]
    values = native_usage(trace(rows))
    assert values["input_tokens"] == inputs and values["output_tokens"] == output
    assert values["reasoning_output_tokens"] is None


def test_explicit_unknown_coverage_is_not_replaced_by_historical_inference():
    values = native_usage({"messages": [{"usage": {
        "inputTokens": 100, "outputTokens": 20, "cachedInputTokens": 0,
        "cacheReportedInputTokens": None, "reasoningOutputTokens": 0,
        "reasoningReportedOutputTokens": None}}]})
    assert values["cached_input_tokens"] is values["reasoning_output_tokens"] is None
    assert values["cache_reported_input_tokens"] is None


def test_pi_collection_keeps_native_evidence_and_normalized_audit_distinct(tmp_path):
    from kinex_eval.agent_adapters.kinex.adapter import KinexAgent
    from kinex_eval.agent_adapters.kinex.trace import collect

    data, output = tmp_path / "data", tmp_path / "logs"
    session = data / "agent/sessions/fresh/session.jsonl"
    session.parent.mkdir(parents=True)
    output.mkdir()
    native = "\n".join(json.dumps(row) for row in [
        {"type": "session", "id": "fresh"},
        {"type": "message", "id": "a", "message": {"role": "assistant", "content": [],
         "usage": {"input": 35, "output": 7, "cacheRead": 0, "cacheWrite": 0, "reasoning": 0}}},
        {"type": "compaction", "id": "b", "summary": "short", "usage": {
            "input": 10, "output": 2, "cacheRead": 0, "cacheWrite": 0, "reasoning": 1}},
        {"type": "message", "id": "error", "message": {"role": "assistant", "content": [],
            "stopReason": "error", "usage": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0}}},
    ]) + "\n"
    session.write_text(native)
    event = {"event": "response.completed", "usage_source": "pi-normalized",
             "cache_coverage": "positive-values-only", "response": {"id": "r1", "usage": {
                 "input_tokens": 35, "output_tokens": 7,
                 "input_tokens_details": {"cached_tokens": None, "cache_write_tokens": None},
                 "output_tokens_details": {"reasoning_tokens": 3}}}}
    audit = json.dumps(event) + "\n"
    (data / "provider-requests.jsonl").write_text(audit)
    collect(data, output)
    assert (output / "session.jsonl").read_bytes() == native.encode()
    assert (output / "provider-requests.jsonl").read_bytes() == audit.encode()
    audited = provider_usage([event])
    assert audited["source"] == "Pi normalized terminal message usage"
    assert audited["response_count"] is None and audited["usage_message_count"] == 1
    values = audit_usage(output)
    assert values["source"] == "Pi normalized session usage"
    assert values["response_count"] is None and values["usage_message_count"] == 2
    assert values["cache_coverage"] == "normalized-values"
    assert values["cached_input_tokens"] == values["cache_write_input_tokens"] == 0
    assert values["cache_reported_input_tokens"] == values["fresh_input_tokens"] == 45
    assert values["reasoning_output_tokens"] == 1 and values["output_tokens"] == 9
    assert values["input_tokens"] == 45
    context = AgentContext()
    KinexAgent(output, model_name="openai/test").populate_context_post_run(context)
    sealed = load_usage(output)
    assert sealed["input_tokens"] == 45 and sealed["reasoning_output_tokens"] == 1
    assert sealed["harbor_mismatches"] == {}
    assert context.n_cache_tokens == sealed["cache_write_input_tokens"] == 0
    assert sealed["fresh_input_tokens"] == 45 and sealed["input_breakdown_complete"]
    assert context.cost_usd is None
    assert len(json.loads((output / "trajectory.json").read_text())["steps"]) == 2
    (data / "provider-requests.jsonl").unlink()
    collect(data, output)
    assert (output / "provider-requests.jsonl").read_text() == ""
    assert audit_usage(output)["input_tokens"] == 45
