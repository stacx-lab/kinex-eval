"""Host-native receipts and simulator outcomes are independent."""

import json
from types import SimpleNamespace

import pytest

from kinex_eval.agent_adapters.kinex.native import claude_token
from kinex_eval.agent_adapters.kinex.native_usage import (
    antigravity_result,
    catalog_pricing,
    codex_prompts,
    native_totals,
)
from kinex_eval.io import read_json, write_json
from kinex_eval.pricing import estimate_usage
from kinex_eval.report import summarize
from kinex_eval.robodojo_report import accepted_trial
from kinex_eval.usage import save_usage


def test_claude_normalizes_cache_writes_and_reported_cost(tmp_path):
    usage = dict(input_tokens=10, cache_read_input_tokens=25, cache_creation_input_tokens=5,
                 output_tokens=12, output_tokens_details={"thinking_tokens": 7})
    values = native_totals("claude", {"usage": usage})
    context = SimpleNamespace(metadata={})
    save_usage(SimpleNamespace(logs_dir=tmp_path), context, values, reported_cost=0.1234)
    assert context.n_input_tokens == 40 and context.n_cache_tokens == 25 and context.n_output_tokens == 12
    assert context.cost_usd == 0.1234 and values["total_tokens"] == 52
    assert values["reasoning_output_tokens"] == 7 and values["fresh_input_tokens"] == 10
    assert read_json(tmp_path / "usage-audit.json") == context.metadata["token_usage"]
    assert read_json(tmp_path / "cost-audit.json")["kind"] == "host_reported_estimate"


def test_claude_login_does_not_export_refresh_token(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    with pytest.raises(ValueError, match="Sign in"):
        claude_token()
    write_json(tmp_path / ".credentials.json", {"claudeAiOauth": {
        "accessToken": "short-lived", "refreshToken": "private", "expiresAt": 10**14}})
    assert claude_token() == "short-lived"


def test_codex_tiers_are_per_prompt_even_when_session_is_long(tmp_path):
    rates = {"input": 10, "cacheRead": 1, "cacheWrite": 12, "output": 50}
    rates["tiers"] = [{**rates, "inputTokensAbove": 100, "input": 25}]
    write_json(tmp_path / "package.json", {"version": "1.0.0"})
    write_json(tmp_path / "dist/providers/data/openai-codex.json",
               {"api": {"chat:test": {"cost": rates}}})
    pricing = catalog_pricing(tmp_path, "openai-codex/test")
    base = dict(input_tokens=60, cached_input_tokens=20, cache_write_input_tokens=5,
                output_tokens=10, reasoning_output_tokens=3)
    double = {k: 2 * v for k, v in base.items()}
    def event(cumulative):
        info = {"last_token_usage": base, "total_token_usage": cumulative}
        return json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": info}})
    (tmp_path / "test.jsonl").write_text("\n".join([event(base), event(base), event(double)]))
    parts = codex_prompts(tmp_path)
    assert len(parts) == 2
    values = native_totals("codex", {"usage": double}, parts)
    assert values["input_tokens"] == 120 and values["output_tokens"] == 20
    assert values["fresh_input_tokens"] == 70 and values["reasoning_output_tokens"] == 6
    assert estimate_usage(values, pricing)["cost_usd"] == pytest.approx(2 * (350+20+60+500) / 1e6)
    # A truncated rollout retains the exact terminal totals but cannot establish tiered cost.
    values = native_totals("codex", {"usage": double}, parts[:1])
    assert values["total_tokens"] == 140
    assert estimate_usage(values, pricing)["cost_usd"] is None


def test_antigravity_completed_steps_and_terminal_summary():
    usage = dict(input_tokens=100, cache_read_tokens=250, thinking_tokens=6, output_tokens=10, total_tokens=110)
    step = dict(event="step_update", step_update=dict(state="DONE", step_index=3, usage=usage))
    result = dict(event="result", result=dict(status="SUCCESS", response="Done", usage=usage))
    summary, parts = antigravity_result(map(json.dumps, [step, step, result]))
    values = native_totals("antigravity", summary, parts)
    assert len(parts) == 1 and values["granularity"] == "prompt"
    assert values["fresh_input_tokens"] == 100 and values["cached_input_tokens"] == 250
    assert values["input_tokens"] == 350 and values["total_tokens"] == 360
    assert values["reasoning_output_tokens"] == 6
    with pytest.raises(RuntimeError):
        antigravity_result([json.dumps({"event": "result", "result": {"status": "ERROR"}})])


def test_same_scores_with_partial_or_absent_accounting(tmp_path):
    for host in ["pi", "codex", "claude", "antigravity"]:
        for slot in range(2):
            root = tmp_path / host / str(slot)
            path = root / "result.json"
            episode = root / "steps/episode_01"
            write_json(path, dict(trial_name=f"{host}-{slot}", task_name=f"name/layout-{slot}",
                                  agent_info={"name": "kinex"}, step_results=[
                                      dict(step_name="episode_01", agent_execution={"finished_at": "now"})]))
            evaluation = dict(protocol="robodojo-v1", task_id="test", dimension="memory", layout_slot=slot,
                              layout_sampling="seeded-native-layouts-v1")
            write_json(episode / "verifier/episode.json",
                       dict(valid=True, planned_episodes=1, native_task="test", score=slot*100,
                            success=bool(slot), initialization={"layout_id": slot}, evaluation=evaluation))
            write_json(episode / "agent/effective-model.json", {"host": host, "model": "example/test"})
            if slot:
                write_json(episode / "agent/usage-audit.json",
                           native_totals("codex", {"usage": {"input_tokens": 8, "output_tokens": 2}}))
            assert accepted_trial(path) == f"layout-{slot}"
    report = summarize(tmp_path)
    assert len(report["robodojo"]) == len(report["usage_by_host"]) == 4
    for group in report["robodojo"]:
        task, = group["tasks"]
        assert group["accepted_episodes"] == 2 and task["complete"] and task["sr"] == task["score"] == 50
        assert task["resources"]["cost_usd"]["total"] is None
        assert task["resources"]["n_input_tokens"]["reported_episodes"] == 1
    result = read_json(path)
    result["step_results"][0]["exception_info"] = {"exception_type": "Timeout"}
    write_json(path, result)
    assert accepted_trial(path) is None


def test_bad_or_missing_supplement_does_not_drop_terminal_totals():
    final = {"usage": {"input_tokens": 15, "cached_input_tokens": 8, "output_tokens": 2}}
    for bad in [{"input_tokens": 1, "cached_input_tokens": 3}, None, {}]:
        result = native_totals("codex", final, [bad])
        assert result["granularity"] == "session" and result["total_tokens"] == 17
        assert result["reasoning_output_tokens"] is None
    invalid = native_totals("claude", {"usage": "unknown"})
    assert not invalid["audit_complete"] and invalid["total_tokens"] is None


def test_missing_antigravity_login_fails_before_starting_harbor(tmp_path, monkeypatch):
    from kinex_eval import runner

    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "task.toml").write_text('[metadata]\ntask_id="offline"')
    options = dict(host="antigravity", model="google/test", jobs=tmp_path / "jobs", name="offline", gpu="0")
    assert runner.run(tmp_path, dry_run=True, **options)["job"]["agents"][0]["kwargs"]["host"] == "antigravity"
    with pytest.raises(ValueError, match="Missing antigravity login"):
        runner.run(tmp_path, **options)
    assert not (tmp_path / "jobs").exists()
