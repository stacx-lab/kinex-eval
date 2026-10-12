import asyncio
import json
import shlex
import sys
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from rlebench2.agent_adapters.instructions import DEVICE_ACCESS, SAVED_RESOURCES
from rlebench2.agent_adapters.kinex.adapter import usage
from rlebench2.agent_adapters.kinex.workspace import prepare as prepare_kinex
from rlebench2.cli import main
from rlebench2.io import read_json, write_json
from rlebench2.report import summarize
from rlebench2.workspace import prepare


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
    from rlebench2.agent_adapters.kinex.adapter import KinexAgent

    with pytest.raises(ValueError):
        KinexAgent(tmp_path, model_name="openai/test", **options)


def test_kinex_native_defaults_and_effort_alias(tmp_path):
    from rlebench2.agent_adapters.kinex.adapter import KinexAgent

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
    assert json.loads(capsys.readouterr().out)["families"] == [
        "task01", "task02", "task03", "task04", "task05", "task06", "task07"]


@pytest.mark.parametrize("models", [None, {"providers": {"openai": {"models": [{"id": "test", "contextWindow": 1000}]}}}])
def test_kinex_invocations_use_fresh_sessions_and_collect_usage(tmp_path, monkeypatch, models):
    from rlebench2.agent_adapters.instructions import DEVICE_ACCESS, SAVED_RESOURCES
    from rlebench2.agent_adapters.kinex import adapter as kinex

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
            if command.endswith("-m rlebench2.workspace --instruction"):
                return SimpleNamespace(return_code=0, stdout=json.dumps(self.instruction_record))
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
    assert all("harness.md" not in text and ".kinex/tools/" in text and ".kinex/skills/" in text
               and ".kinex/memos/" in text for text in env.instructions)
    hook = "/opt/agent-python/bin/python -m rlebench2.agent_adapters.kinex.workspace"
    assert env.calls[1][0] == hook  # Kinex's setup hook runs during agent setup.
    assert sum(command == hook for command, _ in env.calls) == 3
    exports = [options for command, options in env.calls if "-m rlebench2.agent_adapters.kinex.trace " in command]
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
    from rlebench2.task_harness.instructions import MARKER

    env.instruction_record = {"prompt_template": MARKER + "Pick {object}",
                              "prompt": "Pick the specified bottle.\n\n## Episode scene instruction\n\n"
                                        "Pick the green bottle.\n" + DEVICE_ACCESS}
    asyncio.run(agent.run(env.instruction_record["prompt_template"], env, context))
    assert env.instructions[-1].startswith("Pick the specified bottle.\n")
    assert "Episode scene instruction\n\nPick the green bottle." in env.instructions[-1]
    assert "{object}" not in env.instructions[-1] and MARKER not in env.instructions[-1]


def test_kinex_setup_requires_installed_runtime(tmp_path):
    from rlebench2.agent_adapters.kinex.adapter import KinexAgent

    class Environment:
        async def exec(self, command, **kwargs):
            return SimpleNamespace(return_code=1, stderr="missing")

    agent = KinexAgent(tmp_path / "logs", model_name="openai/test")
    with pytest.raises(RuntimeError, match="not installed"):
        asyncio.run(agent.setup(Environment()))


def test_family_loading_is_scoped_to_repository(tmp_path):
    from rlebench2.family_loader import load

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


def test_real_service_episode_cycle_and_workspace_carryover(roboenv_project, tmp_path):
    import roboenv

    coordinator_module = import_module("rlebench2.task_harness.coordinator")
    verifier = import_module("rlebench2.task_harness.verifier")
    fixture = roboenv_project / "tests/fixtures/native-toy"
    task = yaml.safe_load((fixture / "task.yaml").read_text())
    task["backend_kwargs"] = {"max_steps": 100}
    task["stop_on_success"] = True
    task["execution_mode"] = "stepped"
    episodes = []
    for index, seed in enumerate((2, 7)):
        path = tmp_path / f"task-{index}.yaml"
        path.write_text(yaml.safe_dump({**task, "seed": seed}))
        episodes.append({"yaml": str(path), "seed": seed, "max_steps": 100, "task": {"id": "robocasa/fixture"}})
    owner = coordinator_module.Coordinator({
        "episodes": episodes, "catalog": str(fixture / "catalog"),
        "runtime_root": str(tmp_path), "interpreter": sys.executable,
        "python_path": [str(roboenv_project / "src"), str(roboenv_project / "runtime/src")],
        "advertise_host": "127.0.0.1", "port": 0,
    }, tmp_path / "state")
    try:
        owner.start_next()
        first_session = owner.running.record["session"]
        workspace = tmp_path / "workspace"
        prepare(owner.public, workspace)
        assert (workspace / "harness.md").is_file()
        assert not (workspace / "devices").exists()
        assert not (workspace / ".environment.json").exists()
        assert "controller" in (workspace / "harness.md").read_text()
        assert not (workspace / "AGENTS.md").exists()
        assert not (workspace / "CLAUDE.md").exists()
        assert not (workspace / "TASK.md").exists()
        assert not (workspace / "ENVIRONMENT.md").exists()
        assert not (workspace / ".kinex").exists()
        kinex_only = tmp_path / "kinex-only"
        prepare(owner.public, kinex_only)
        (kinex_only / "instruction.md").write_text(SAVED_RESOURCES + "\n\n" + DEVICE_ACCESS)
        (kinex_only / "instruction.md").chmod(0o444)
        (kinex_only / "tools/controller.py").write_text("# Learned controller\n")
        prepare_kinex(owner.public, kinex_only)
        assert (kinex_only / ".kinex/devices/controller/driver.py").is_file()
        for name in ("harness.md", "devices", ".environment.json", "tools", "skills", "memos"):
            assert not (kinex_only / name).exists()
        prompt = (kinex_only / "instruction.md").read_text()
        assert "harness.md" not in prompt
        assert ".kinex/skills/" in prompt and ".kinex/tools/" in prompt
        assert (kinex_only / ".kinex/tools/controller.py").read_text() == "# Learned controller\n"
        assert (kinex_only / ".kinex/devices/_roboenv.py").is_file()
        assert not list((kinex_only / ".kinex/devices").glob("*/_roboenv.py"))
        with roboenv.connect(owner.running.endpoint) as env:
            feedback = env.device("controller").write([0.3])["simulation"]
            assert feedback["terminal"] and "success" not in feedback and "reason" not in feedback
            assert "success" not in env.status()
            assert env.stop()["success"]
            assert "success" not in env.status()
        assert not (workspace / "reflections").exists()
        (workspace / "memos/controller.md").write_text("A single push worked. Reuse it.")
        (kinex_only / ".kinex/skills/learned.md").write_text("agent-authored skill")
        (kinex_only / ".kinex/memos/controller.md").write_text("Reuse the controller.")
        report = owner.finish(1)
        assert owner.finish(1) == report
        result = verifier.validate_episode(report, spec={"seed": 2, "max_steps": 100, "task": {"id": "robocasa/fixture"}},
            journal=owner.private / "episode_01/evidence/journal/actions.jsonl")
        assert result["success"] and result["steps"] == 50
        owner.start_next()
        assert owner.running.record["session"] != first_session
        prepare(owner.public, workspace)
        assert (workspace / "harness.md").is_file()
        assert not (workspace / "devices").exists()
        assert not (workspace / ".environment.json").exists()
        assert not (workspace / "AGENTS.md").exists()
        assert not (workspace / "CLAUDE.md").exists()
        assert not (workspace / "TASK.md").exists()
        assert not (workspace / "ENVIRONMENT.md").exists()
        # Shared task setup runs first; the Kinex adapter then selects its own layout.
        prepare(owner.public, kinex_only)
        assert (kinex_only / "harness.md").is_file()
        assert (kinex_only / "tools").is_dir()
        prepare_kinex(owner.public, kinex_only)
        assert not (kinex_only / "harness.md").exists()
        assert not (kinex_only / "tools").exists()
        assert (kinex_only / "instruction.md").read_text() == prompt
        assert "Reuse it" in (workspace / "memos/controller.md").read_text()
        (workspace / "memos/controller.md").write_text("Updated controller notes.")
        prepare(owner.public, workspace)
        assert (workspace / "memos/controller.md").read_text() == "Updated controller notes."
        assert (kinex_only / ".kinex/skills/learned.md").read_text() == "agent-authored skill"
        assert (kinex_only / ".kinex/memos/controller.md").read_text() == "Reuse the controller."
        assert (kinex_only / ".kinex/tools/controller.py").is_file()
        connection = read_json(kinex_only / ".kinex/devices/controller/connection.json")
        assert connection["session"] == owner.running.record["session"]
        second = owner.finish(2)
        result = verifier.validate_episode(second, spec={"seed": 7, "max_steps": 100, "task": {"id": "robocasa/fixture"}},
            journal=owner.private / "episode_02/evidence/journal/actions.jsonl")
        assert not result["success"] and result["steps"] == 0
    finally:
        owner.close()


def test_kinex_resource_migration_does_not_replace_learned_files(tmp_path):
    from rlebench2.agent_adapters.kinex.workspace import move_resources

    previous, native = tmp_path / "tools", tmp_path / ".kinex/tools"
    previous.mkdir()
    native.mkdir(parents=True)
    (previous / "controller.py").write_text("previous controller")
    (native / "controller.py").write_text("native controller")
    with pytest.raises(FileExistsError, match="already exists"):
        move_resources(previous, native)
    assert (previous / "controller.py").read_text() == "previous controller"
    assert (native / "controller.py").read_text() == "native controller"


def test_kinex_resource_migration_handles_overlay_rename(tmp_path, monkeypatch):
    import errno
    import os

    from rlebench2.agent_adapters.kinex.workspace import move_resources

    previous, native = tmp_path / "tools", tmp_path / ".kinex/tools"
    previous.mkdir()
    native.parent.mkdir()
    (previous / "controller.py").write_text("retained controller")

    def cross_device(*args, **kwargs):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(os, "rename", cross_device)
    move_resources(previous, native)
    assert (native / "controller.py").read_text() == "retained controller"
    assert not previous.exists()


def test_default_workspace_does_not_invoke_kinex_hook(tmp_path):
    public, workspace = tmp_path / "public", tmp_path / "workspace"
    write_json(public / "current.json", {"directory": "episode_01"})
    (public / "episode_01").mkdir()
    (public / "episode_01/harness.md").write_text("Public robot facts")
    (workspace / ".kinex").mkdir(parents=True)
    (workspace / ".kinex/keep.md").write_text("An existing agent file")
    prepare(public, workspace)
    assert (workspace / "harness.md").read_text() == "Public robot facts"
    assert (workspace / "tools").is_dir()
    assert (workspace / ".kinex/keep.md").read_text() == "An existing agent file"
    assert not (workspace / ".kinex/devices").exists()
