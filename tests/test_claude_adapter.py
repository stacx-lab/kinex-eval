"""Claude's cumulative counters include child sessions and background turns."""

import json

import pytest
from harbor.models.agent.context import AgentContext

from kinex_eval.activity import load_activity
from kinex_eval.agent_adapters.claude_code import ClaudeCodeAgent
from kinex_eval.agent_adapters.request_policy import configure
from kinex_eval.report import execution_status
from kinex_eval.usage import audit_usage, load_usage, require_complete_usage

ADAPTER = "kinex_eval.agent_adapters.claude_code:ClaudeCodeAgent"
MODEL = "claude-opus-5-5"


def message(identifier):
    return {"type": "assistant", "message": {"id": identifier, "model": MODEL,
        "usage": {"input_tokens": 10, "cache_creation_input_tokens": 3,
                  "cache_read_input_tokens": 7, "output_tokens": 2,
                  "output_tokens_details": {"thinking_tokens": 0}},
        "content": [{"type": "tool_use", "id": "tool-" + identifier, "name": "Bash"}]}}


def terminal(count, *, failed=False):
    return {"type": "result", "subtype": "success", "is_error": failed,
        "api_error_status": 503 if failed else None,
        # This is per main turn and must not be treated as the session total.
        "usage": {"input_tokens": 10, "output_tokens": 2},
        "total_cost_usd": 0.01 * count,
        "modelUsage": {MODEL: {"inputTokens": 10 * count, "outputTokens": 2 * count,
            "cacheReadInputTokens": 7 * count, "cacheCreationInputTokens": 3 * count}}}


def save(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")


@pytest.mark.parametrize("alias", [False, True])
def test_claude_usage_includes_children_deduplicates_blocks_and_reconciles_last_result(tmp_path, alias):
    save(tmp_path / "sessions/projects/main.jsonl", [message("one"), message("one"), message("three")])
    save(tmp_path / "sessions/projects/main/subagents/child.jsonl", [message("two")])
    final = terminal(3)
    if alias:
        final["modelUsage"] = {MODEL + "[1m]": {**final["modelUsage"][MODEL], "canonicalModel": MODEL}}
    save(tmp_path / "claude-code.txt", [message("one"), terminal(2), final])
    usage = audit_usage(tmp_path)
    require_complete_usage(usage)
    assert usage["input_tokens"] == 60
    assert usage["output_tokens"] == 6
    assert usage["cached_input_tokens"] == 21
    assert usage["cache_write_input_tokens"] == 9
    assert usage["response_count"] == 3
    assert usage["reasoning_output_tokens"] == 0
    assert usage["estimated_cost_usd"] == 0.03 and usage["cost_usd"] is None
    assert load_activity(tmp_path)["model_tool_calls"] == 3
    adapter = ClaudeCodeAgent(tmp_path, model_name=MODEL)
    context = AgentContext()
    adapter.populate_context_post_run(context)
    assert context.n_input_tokens == 60 and context.n_output_tokens == 6
    assert context.cost_usd is None
    sealed = context.metadata["token_usage"]
    assert load_usage(tmp_path) == sealed
    require_complete_usage(sealed)
    assert sealed["cache_write_input_tokens"] == 9
    assert sealed["reasoning_output_tokens"] == 0
    assert sealed["harbor_mismatches"] == {}
    # A lost child transcript cannot silently pass the complete-usage gate.
    (tmp_path / "sessions/projects/main/subagents/child.jsonl").unlink()
    adapter.populate_context_post_run(context)
    usage = load_usage(tmp_path)
    assert usage["known_input_tokens"] == 40 and usage["input_tokens"] is None
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(usage)


def test_claude_exhausted_request_preserves_reported_usage_and_interruption(tmp_path):
    synthetic = message("error")
    synthetic["message"]["model"] = "<synthetic>"
    synthetic["message"]["usage"] = {"input_tokens": 0, "output_tokens": 0}
    save(tmp_path / "agent/sessions/projects/main.jsonl", [message("one"), synthetic])
    save(tmp_path / "agent/claude-code.txt", [terminal(1, failed=True)])
    adapter = ClaudeCodeAgent(tmp_path / "agent", model_name=MODEL)
    context = AgentContext()
    adapter.populate_context_post_run(context)
    usage = load_usage(tmp_path / "agent")
    require_complete_usage(usage)
    assert usage["response_count"] == 1 and usage["failed_turns"] == 1
    assert execution_status({}, tmp_path) == {"status": "interrupted", "reason": "provider_error"}
    (tmp_path / "agent/claude-code.txt").write_text("")
    adapter.populate_context_post_run(context)
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(load_usage(tmp_path / "agent"))


@pytest.mark.parametrize("thinking", [1, 0, None])
def test_claude_reasoning_comes_from_harbor_steps(tmp_path, thinking):
    row = message("one")
    row["message"]["usage"]["output_tokens_details"] = {"thinking_tokens": thinking} if thinking is not None else None
    synthetic = message("error")
    synthetic["message"]["model"] = "<synthetic>"
    synthetic["message"]["usage"] = {"input_tokens": 0, "output_tokens": 0}
    save(tmp_path / "sessions/projects/main.jsonl", [row, synthetic])
    save(tmp_path / "claude-code.txt", [terminal(1)])
    context = AgentContext()
    ClaudeCodeAgent(tmp_path, model_name=MODEL).populate_context_post_run(context)
    assert context.metadata["token_usage"]["reasoning_output_tokens"] == thinking
    assert context.n_output_tokens == 2  # Reasoning is already included.


def test_claude_native_retry_and_model_pinning(tmp_path):
    options = configure(ADAPTER, {"reasoning_effort": "high", "capacity_retry_wait_ms": 12345,
                                 "extra_env": {"CLAUDE_CODE_MAX_RETRIES": "1"}})
    assert options["extra_env"]["CLAUDE_CODE_MAX_RETRIES"] == "50"
    assert options["extra_env"]["CLAUDE_CODE_RETRY_WATCHDOG"] == "1"
    assert options["extra_env"]["CLAUDE_CODE_RETRY_WATCHDOG_MAX_WAIT_MS"] == "12345"
    agent = ClaudeCodeAgent(tmp_path, model_name=MODEL, **options)
    env = agent._resolve_auth_env()
    assert env["CLAUDE_CODE_SUBAGENT_MODEL"] == MODEL
    assert env["CLAUDE_CODE_SUBAGENT_MODEL_FORCE"] == "1"
    assert env["CLAUDE_CODE_EFFORT_LEVEL"] == "high"
    assert env["CLAUDE_CODE_NO_MODEL_FALLBACK"] == "1"
    assert all(env[f"ANTHROPIC_DEFAULT_{tier}_MODEL"] == MODEL for tier in ["OPUS", "SONNET", "HAIKU", "FABLE"])
    assert "--effort high" in agent.build_cli_flags()
    with pytest.raises(ValueError, match="2.1.295"):
        configure(ADAPTER, {"version": "2.1.245"})
