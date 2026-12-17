import asyncio
import json
import shlex
from pathlib import Path
from types import SimpleNamespace

import pytest

from kinex_eval.agent_adapters.instructions import SAVED_RESOURCES
from kinex_eval.cli import main
from kinex_eval.io import write_json
from kinex_eval.report import summarize
from kinex_eval.task_harness.sim_runtime import ACCESS
from kinex_eval.workspace import prepare


@pytest.mark.parametrize("options", [
    {"effort": "low", "reasoning_effort": "high"}, {"max_steps": 100},
    {"max_steps": False}, {"service_tier": "invalid"},
])
def test_kinex_rejects_ambiguous_or_obsolete_settings(tmp_path, options):
    from kinex_eval.agent_adapters.kinex.adapter import KinexAgent

    with pytest.raises(ValueError):
        KinexAgent(tmp_path, model_name="openai/test", **options)


def test_kinex_native_defaults_and_effort_alias(tmp_path):
    from kinex_eval.agent_adapters.kinex.adapter import KinexAgent

    native = KinexAgent(tmp_path, model_name="openai/test")
    assert native.effort is None and native.service_tier is None
    aliased = KinexAgent(tmp_path, model_name="openai/test", reasoning_effort="low")
    assert aliased.effort == "low"
    with pytest.raises(ValueError, match="openai"):
        KinexAgent(tmp_path, model_name="anthropic/test", service_tier="default")


def test_report_joins_episode_evidence_and_harbor_usage(tmp_path):
    trial = tmp_path / "job/trial"
    write_json(trial / "result.json", {
        "trial_name": "test", "task_name": "task", "agent_info": {"name": "kinex"},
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


def test_shipped_families_default_to_basic_devices():
    from kinex_eval.family_loader import load

    root = Path(__file__).resolve().parents[1]
    for build in (root / "tasks").glob("task*/build.py"):
        family = load(root, build.parent.name)
        assert family.configuration().environment.get("configuration") in (None, "default", "basic"), build


def test_cli_discovers_task_family(capsys):
    assert main(["--repo", str(Path(__file__).resolve().parents[1]), "list"]) == 0
    assert json.loads(capsys.readouterr().out)["families"] == [
        "task01", "task02", "task03", "task04", "task05", "task06"]


@pytest.mark.parametrize("models", [None, {"providers": {"openai": {"models": [{"id": "test", "contextWindow": 1000}]}}}])
def test_kinex_invocations_use_fresh_sessions_and_collect_usage(tmp_path, monkeypatch, models):
    from kinex_eval.agent_adapters.kinex import adapter as kinex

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
            if command.endswith("-m kinex_eval.workspace --instruction"):
                return SimpleNamespace(return_code=0, stdout=json.dumps(self.instruction_record))
            return SimpleNamespace(return_code=0, stdout='{"revision": "fixture"}')

        async def download_file(self, _, destination):
            if destination.name == "provider-requests.jsonl":
                destination.write_text("")
                return
            from kinex_eval.agent_adapters.kinex.trace import trace
            rows = [{"type": "session", "id": "fixture"}, {"type": "message", "id": "one",
                     "message": {"role": "assistant", "content": [], "usage": {
                         "input": 5, "output": 2, "cacheRead": 0, "cacheWrite": 0}}}]
            if destination.name == "session.jsonl":
                destination.write_text("\n".join(json.dumps(row) for row in rows))
            else:
                write_json(destination, trace(rows))

    env = Environment()
    agent = kinex.KinexAgent(tmp_path / "logs", model_name="openai/test", effort="high", models=models)
    context = SimpleNamespace()
    asyncio.run(agent.setup(env))
    for _ in range(2):
        asyncio.run(agent.run("Follow instruction.md\n" + SAVED_RESOURCES + "\n" + ACCESS,
                              env, context))
    commands = [command for command, _ in env.calls if command.startswith("node ")]
    runs = [options for command, options in env.calls if command.startswith("node ")]
    assert len(runs) == 2
    assert all(shlex.split(command)[0] == "node" and shlex.split(command)[2] == "/opt/kinex"
               for command in commands)
    assert agent.version() == "fixture"
    assert context.metadata["kinex_revision"] == "fixture"
    assert all("device-support" not in options["env"]["PYTHONPATH"] for options in runs)
    assert all(text.startswith("Follow instruction.md") and ".kinex/devices/" in text
               for text in env.instructions)
    assert all("harness.md" not in text and ".kinex/tools/" in text and ".kinex/skills/" in text
               and ".kinex/memos/" in text for text in env.instructions)
    hook = "/opt/agent-python/bin/python -m kinex_eval.agent_adapters.kinex.workspace"
    assert env.calls[1][0] == hook  # Kinex's setup hook runs during agent setup.
    assert sum(command == hook for command, _ in env.calls) == 3
    exports = [options for command, options in env.calls if "-m kinex_eval.agent_adapters.kinex.trace " in command]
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
    from kinex_eval.agent_adapters.instructions import MARKER, template_digest

    env.instruction_record = {"prompt_template_sha256": template_digest(MARKER + "Pick {object}"),
                              "prompt": "Pick the green bottle.\n" + ACCESS}
    asyncio.run(agent.run(MARKER + "Pick {object}", env, context))
    assert env.instructions[-1].startswith("Pick the green bottle.\n")
    assert "{object}" not in env.instructions[-1] and MARKER not in env.instructions[-1]


def test_kinex_setup_requires_installed_runtime(tmp_path):
    from kinex_eval.agent_adapters.kinex.adapter import KinexAgent

    class Environment:
        async def exec(self, command, **kwargs):
            return SimpleNamespace(return_code=1, stderr="missing")

    agent = KinexAgent(tmp_path / "logs", model_name="openai/test")
    with pytest.raises(RuntimeError, match="not installed"):
        asyncio.run(agent.setup(Environment()))


def test_family_loading_is_scoped_to_repository(tmp_path):
    from kinex_eval.family_loader import load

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


@pytest.mark.parametrize("extra,error", [
    ({"image": "kinex-sim-robocasa:latest"}, "immutable image"),
    ({"backend": "libero"}, "mismatch"),
    ({"schema": "other/deployment/1"}, "mismatch"),
])
def test_deployment_requires_an_immutable_image_of_its_backend(tmp_path, extra, error):
    from kinex_eval.task_harness.catalog import deployment

    path = tmp_path / "deployment.json"
    write_json(path, {"schema": "kinex-sim/deployment/1", "backend": "robocasa", "image": "sha256:" + "a" * 64})
    assert deployment(path, "robocasa")["backend"] == "robocasa"
    write_json(path, {**json.loads(path.read_text()), **extra})
    with pytest.raises(ValueError, match=error):
        deployment(path, "robocasa")


def test_kinex_resource_migration_does_not_replace_learned_files(tmp_path):
    from kinex_eval.agent_adapters.kinex.workspace import move_resources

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

    from kinex_eval.agent_adapters.kinex.workspace import move_resources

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


def test_kinex_workspace_projects_shipped_lib_programs_and_skills(tmp_path):
    """A configuration's library, programs and skills reach the agent; files it saved itself are kept."""
    from kinex_eval.agent_adapters.kinex.workspace import prepare

    public, workspace = tmp_path / "public", tmp_path / "workspace"
    export = public / "episode_01"
    write_json(public / "current.json", {"directory": "episode_01"})
    shipped = {".kinex/lib/dojo.py": "library", ".kinex/programs/pour.py": "program",
               ".kinex/skills/dojo-motion/SKILL.md": "shipped motion", ".kinex/skills/dojo-grasping/SKILL.md": "grasping",
               ".kinex/devices/left_arm/profile.yaml": "operations: {}", ".kinex/workspace.yaml": "robot: {}",
               ".kinex/kinex.json": "{}", "harness.md": "harness"}
    for name, text in shipped.items():
        (export / name).parent.mkdir(parents=True, exist_ok=True)
        (export / name).write_text(text)
    learned = workspace / ".kinex/skills/dojo-motion/SKILL.md"
    learned.parent.mkdir(parents=True)
    learned.write_text("learned motion")
    prepare(public, workspace)
    for name in (".kinex/lib/dojo.py", ".kinex/programs/pour.py", ".kinex/skills/dojo-grasping/SKILL.md"):
        assert (workspace / name).read_text() == shipped[name]
    assert learned.read_text() == "learned motion"


def test_workspace_recording_separates_shipped_from_learned(tmp_path):
    """Shipped library, programs and skills are recorded as shipped, not as files the agent wrote."""
    from kinex_eval.recording import snapshot
    from kinex_eval.workspace import shipped_files

    export, workspace = tmp_path / "export", tmp_path / "workspace"
    shipped = {".kinex/lib/dojo.py": "library", ".kinex/programs/pour.py": "program",
               ".kinex/skills/dojo-motion/SKILL.md": "motion", ".kinex/skills/dojo-grasping/SKILL.md": "grasping"}
    written = {**shipped, ".kinex/skills/dojo-grasping/SKILL.md": "grasping, revised by the agent",
               ".kinex/skills/my-pick/SKILL.md": "learned", ".kinex/devices/left_arm/profile.yaml": "operations: {}"}
    for root, contents in ((export, shipped), (workspace, written)):
        for name, text in contents.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text)
    report = snapshot(workspace, tmp_path / "out", tmp_path / "previous.json", shipped=shipped_files(export))
    assert report["shipped"] == [".kinex/lib/dojo.py", ".kinex/programs/pour.py", ".kinex/skills/dojo-motion/SKILL.md"]
    assert report["learned"] == [".kinex/skills/dojo-grasping/SKILL.md", ".kinex/skills/my-pick/SKILL.md"]
    assert report["files"][".kinex/devices/left_arm/profile.yaml"]["origin"] == "input"
    assert report["shipped_reference"] is True
    unreferenced = snapshot(workspace, tmp_path / "out2", tmp_path / "previous2.json")
    assert unreferenced["shipped_reference"] is False and not unreferenced["shipped"]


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


@pytest.mark.parametrize("recovers,authorization_failed", [(True, False), (False, False), (False, True)])
def test_session_recovery_preserves_logs_and_does_not_retry_valid_task_failure(
        tmp_path, monkeypatch, recovers, authorization_failed):
    from kinex_eval import runner

    calls = []
    usage = {"accounting": "successful-responses", "audit_complete": True,
             "response_ids_complete": True, "input_tokens": 1, "output_tokens": 1,
             "cached_input_tokens": 0, "cache_write_input_tokens": 0,
             "fresh_input_tokens": 1, "reasoning_output_tokens": 0,
             "session_complete": True, "cost_usd": .00006, "cost": {"complete": True}}
    def launch(config, *args):
        calls.append(config)
        destination = tmp_path / config["job_name"]
        destination.mkdir()
        (destination / "original.log").write_text("Preserved failed-session evidence")
        for task in config["tasks"]:
            name = Path(task["path"]).name
            trial = destination / name
            step = trial / "steps/episode_01"
            write_json(trial / "result.json", {"task_name": name, "step_results": [{
                "step_name": "episode_01", "agent_execution": {"finished_at": "2026-11-18T00:00:00Z"}}]})
            write_json(step / "verifier/episode.json", {"valid": True, "success": False})
            complete = name == "valid" or recovers and len(calls) > 1
            write_json(step / "agent/usage-audit.json", usage if complete else {
                **usage, "input_tokens": None, "authorization_failed": authorization_failed})
            # Recovery must only read sealed receipts, never parse raw sessions.
            (step / "agent/session.jsonl").write_text("Not a session; deliberately unparsable")
        return {"jobs": str(destination), "returncode": 0}

    monkeypatch.setattr(runner, "_launch", launch)
    result = runner._launch_with_recovery({"tasks": [{"path": "/generated/broken"}, {"path": "/generated/valid"}],
                                    "job_name": "offline", "jobs_dir": str(tmp_path)}, {}, (), ())
    assert all(config["tasks"] == [{"path": "/generated/broken"}] for config in calls[1:])
    assert len(calls) == (1 if authorization_failed else 2 if recovers else 4)
    assert (tmp_path / "offline/original.log").read_text() == "Preserved failed-session evidence"
    assert result["returncode"] == (0 if recovers else 1)
    assert bool(result["pending"]) is not recovers
    assert json.loads(Path(result["recovery"]).read_text())["complete"] is recovers
    assert result["blocked"] == ("provider_authentication" if authorization_failed else None)


def test_episode_pool_assigns_next_episode_to_available_gpu(tmp_path, monkeypatch):
    from threading import Event

    from kinex_eval import runner

    released = Event()
    assignments = {}

    def launch(config, variables, unsets, extra):
        assert config["n_concurrent_trials"] == len(config["tasks"]) == 1
        task = config["tasks"][0]["path"]
        assignments[task] = variables["KINEX_EVAL_GPU"]
        if task == "slow":
            assert released.wait(5)
        elif task == "last":
            released.set()
        return {"returncode": 0, "name": config["job_name"]}

    monkeypatch.setattr(runner, "_launch_with_recovery", launch)
    config = {"tasks": [{"path": task} for task in ("slow", "fast", "last")],
              "job_name": "pool", "jobs_dir": str(tmp_path)}
    result = runner._episode_pool(config, {}, (), (), ["cuda:2", "cuda:5"])
    assert assignments["fast"] == assignments["last"] != assignments["slow"]
    assert len({r["name"] for r in result["runs"]}) == 3 and result["returncode"] == 0


def test_episode_pool_runs_slots_per_device(tmp_path, monkeypatch):
    from threading import Barrier

    from kinex_eval import runner

    together = Barrier(4, timeout=5)
    devices = []

    def launch(config, variables, unsets, extra):
        devices.append(variables["KINEX_EVAL_GPU"])
        together.wait()  # all four episodes run at once: two slots on each of two devices
        return {"returncode": 0, "name": config["job_name"]}

    monkeypatch.setattr(runner, "_launch_with_recovery", launch)
    config = {"tasks": [{"path": str(i)} for i in range(4)], "job_name": "slots", "jobs_dir": str(tmp_path)}
    result = runner._episode_pool(config, {}, (), (), ["cuda:2", "cuda:5"], slots=2)
    assert sorted(devices) == ["2", "2", "5", "5"] and result["returncode"] == 0


def test_episode_pool_stops_new_episodes_on_auth_failure(tmp_path, monkeypatch):
    from kinex_eval import runner

    monkeypatch.setattr(runner, "_launch_with_recovery", lambda *args: {
        "returncode": 1, "blocked": "provider_authentication"})
    config = {"tasks": [{"path": str(i)} for i in range(3)],
              "job_name": "auth", "jobs_dir": str(tmp_path)}
    result = runner._episode_pool(config, {}, (), (), ["cuda:4"])
    assert len(result["runs"]) == 1 and len(result["pending"]) == 2
    assert result["returncode"] == 1
