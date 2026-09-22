import asyncio
import json
import shlex
from pathlib import Path
from types import SimpleNamespace

import pytest

from rlebench2.agents.kinex import usage
from rlebench2.cli import main
from rlebench2.io import write_json
from rlebench2.report import summarize


def test_kinex_usage_keeps_unavailable_cost_unknown():
    assert usage({"messages": []})["n_input_tokens"] is None
    counts = usage({"messages": [{"usage": {"inputTokens": 10, "outputTokens": 3}},
                                   {"usage": {"inputTokens": 20, "outputTokens": 7}}]})
    assert counts == {"n_input_tokens": 30, "n_output_tokens": 10, "cost_usd": None}


@pytest.mark.parametrize("options", [
    {"effort": "low", "reasoning_effort": "high"}, {"max_steps": 100},
    {"max_steps": False}, {"service_tier": "invalid"},
])
def test_kinex_rejects_ambiguous_or_obsolete_settings(tmp_path, options):
    from rlebench2.agents.kinex import KinexAgent

    with pytest.raises(ValueError):
        KinexAgent(tmp_path, model_name="openai/test", **options)


def test_kinex_native_defaults_and_effort_alias(tmp_path):
    from rlebench2.agents.kinex import KinexAgent

    native = KinexAgent(tmp_path, model_name="openai/test")
    assert native.effort is None and native.service_tier is None
    aliased = KinexAgent(tmp_path, model_name="openai/test", reasoning_effort="low")
    assert aliased.effort == "low"
    with pytest.raises(ValueError, match="openai"):
        KinexAgent(tmp_path, model_name="anthropic/test", service_tier="default")


def test_report_joins_episode_evidence_and_harbor_usage(tmp_path):
    trial = tmp_path / "job/trial"
    write_json(trial / "result.json", {
        "trial_name": "test", "task_name": "task", "agent_info": {"name": "codex"},
        "verifier_result": {"rewards": {"reward": 0.2}},
        "step_results": [{"step_name": "episode_01", "agent_result": {
            "n_input_tokens": 42, "n_output_tokens": 7, "cost_usd": None},
            "agent_execution": {"started_at": "2026-01-01T00:00:00+00:00",
                                "finished_at": "2026-01-01T00:00:10+00:00"}}],
    })
    write_json(trial / "steps/episode_01/verifier/episode.json", {
        "episode": 1, "planned_episodes": 5, "valid": True, "success": True, "steps": 30,
    })
    report = summarize(tmp_path / "job")
    episode = report["trials"][0]["episodes"][0]
    assert report["trials"][0]["complete"] is False
    assert report["valid_trials"] == 0
    assert episode["wall_time_sec"] == 10
    assert episode["usage"]["cost_usd"] is None
    assert report["learning_curve"][0]["success_rate"] == 1
    assert (tmp_path / "job/report.md").is_file()


def test_cli_discovers_task_family(capsys):
    assert main(["--repo", str(Path(__file__).resolve().parents[1]), "list"]) == 0
    assert json.loads(capsys.readouterr().out)["families"] == ["task01", "task02"]


@pytest.mark.parametrize("models", [None, {"providers": {"openai": {"models": [{"id": "test", "contextWindow": 1000}]}}}])
def test_kinex_invocations_use_fresh_sessions_and_collect_usage(tmp_path, monkeypatch, models):
    from rlebench2.agents import kinex
    from rlebench2.agents.instructions import DEVICE_ACCESS, SAVED_RESOURCES

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://gateway.example/v1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "other-provider")

    class Environment:
        calls = []
        instructions = []
        configs = []
        models = []

        async def upload_file(self, source, destination):
            if source.name == "models.json":
                self.models.append((destination, json.loads(source.read_text())))
            elif source.name == "instruction.txt":
                self.configs.append(destination)
                self.instructions.append(source.read_text())

        async def exec(self, command, **kwargs):
            self.calls.append((command, kwargs))
            return SimpleNamespace(return_code=0, stdout='{"identity": "fixture"}')

        async def download_file(self, _, destination):
            if destination.name == "provider-requests.jsonl":
                destination.write_text("")
                return
            write_json(destination, {"messages": [{"usage": {"inputTokens": 5, "outputTokens": 2}}]})

    env = Environment()
    agent = kinex.KinexAgent(tmp_path / "logs", model_name="openai/test", effort="high", models=models)
    context = SimpleNamespace()
    asyncio.run(agent.setup(env))
    for _ in range(2):
        asyncio.run(agent.run("Follow instruction.md\n" + SAVED_RESOURCES + "\n" + DEVICE_ACCESS,
                              env, context))
    commands = [command for command, _ in env.calls if command.startswith("node ")]
    runs = [options for command, options in env.calls if command.startswith("node ")]
    assert len(runs) == 2
    assert all(shlex.split(command)[0] == "node" and shlex.split(command)[2] == "/opt/kinex"
               for command in commands)
    assert agent.version() == "fixture"
    assert context.metadata["kinex_identity"] == "fixture"
    assert all("device-support" not in options["env"]["PYTHONPATH"] for options in runs)
    assert all(text.startswith("Follow instruction.md") and ".kinex/devices/" in text
               for text in env.instructions)
    assert all("harness.md" not in text and ".kinex/tool/" in text and ".kinex/skill/" in text
               and ".kinex/memos/" in text for text in env.instructions)
    hook = "/opt/agent-python/bin/python -m rlebench2.agents.kinex_workspace"
    assert env.calls[1][0] == hook  # Kinex's setup hook runs during agent setup.
    assert sum(command == hook for command, _ in env.calls) == 3
    exports = [options for command, options in env.calls if "-m rlebench2.agents.kinex_trace " in command]
    assert exports == [{**run, "timeout_sec": 30} for run in runs]
    expected_models = json.loads(json.dumps(models or {"providers": {}}))
    expected_models["providers"].setdefault("openai", {})["baseUrl"] = "http://gateway.example/v1"
    assert env.models == [(run["env"]["KINEX_CONFIG_DIR"] + "/agent/models.json", expected_models)
                          for run in runs]
    assert runs[0]["env"]["KINEX_DATA_DIR"] != runs[1]["env"]["KINEX_DATA_DIR"]
    assert runs[0]["env"]["OPENAI_API_KEY"] == "test-key"
    assert runs[0]["env"]["OPENAI_BASE_URL"] == "http://gateway.example/v1"
    assert "ANTHROPIC_API_KEY" not in runs[0]["env"]
    assert context.n_input_tokens == 5 and context.cost_usd is None
    cleanups = [command for command, _ in env.calls if command.startswith("rm -rf ")]
    assert all(path in command.split() for path, command in zip(env.configs, cleanups, strict=True))


def test_kinex_setup_requires_installed_runtime(tmp_path):
    from rlebench2.agents.kinex import KinexAgent

    class Environment:
        async def exec(self, command, **kwargs):
            return SimpleNamespace(return_code=1, stderr="missing")

    agent = KinexAgent(tmp_path / "logs", model_name="openai/test")
    with pytest.raises(RuntimeError, match="not installed"):
        asyncio.run(agent.setup(Environment()))


def test_family_loading_is_scoped_to_repository(tmp_path):
    from rlebench2.families import load

    for name in ("first", "second"):
        directory = tmp_path / name / "tasks/task01"
        directory.mkdir(parents=True)
        (directory / "__init__.py").write_text("")
        (directory / "config.py").write_text(f'NAME = "{name}"\n')
        (directory / "build.py").write_text("from .config import NAME\n")
    first = load(tmp_path / "first", "task01")
    second = load(tmp_path / "second", "task01")
    assert first.NAME == "first" and second.NAME == "second"
    assert load(tmp_path / "first", "task01") is first


@pytest.mark.parametrize("extra", [
    {"mounts": [{"source": "missing-host-depot", "target": "/opt/roboenv/runtime/assets",
                 "read_only": True}]},
    {"interpreter_mode": "external"},
])
def test_deployment_requires_image_contained_runtime(tmp_path, extra):
    from rlebench2.roboenv import deployment

    path = tmp_path / "deployment.json"
    write_json(path, {"schema": "roboenv/deployment/1", "backend": "robocasa",
                      "legacy_tree_required": False, "image": "sha256:" + "a" * 64, **extra})
    with pytest.raises(ValueError, match="runtime and assets in the image"):
        deployment(path, "robocasa")
