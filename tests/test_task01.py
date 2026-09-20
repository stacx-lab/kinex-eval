import json
import sys
from importlib import import_module

import pytest
import yaml

from rlebench2.agents.instructions import DEVICE_ACCESS, SAVED_RESOURCES
from rlebench2.agents.kinex_workspace import prepare as prepare_kinex
from rlebench2.io import read_json, write_json
from rlebench2.workspace import prepare


def test_protocol_rejects_ambiguous_budget_and_seed_sequences(family, tmp_path):
    data = family.configuration().as_dict()
    for change in ({"episodes": 0}, {"seeds": [0]}, {"seeds": [0] * 5},
                   {"safety_timeout_sec": float("nan")}):
        path = tmp_path / "config.yaml"
        altered = {**data, "protocol": {**data["protocol"], **change}}
        path.write_text(yaml.safe_dump(altered))
        with pytest.raises(ValueError):
            family.configuration(path)


def test_real_service_episode_cycle_and_workspace_carryover(family, roboenv_project, tmp_path):
    import roboenv

    coordinator_module = import_module(family.__package__ + ".harness.coordinator")
    verifier = import_module(family.__package__ + ".harness.verify")
    fixture = roboenv_project / "tests/fixtures/native-toy"
    task = yaml.safe_load((fixture / "task.yaml").read_text())
    task["backend_kwargs"] = {"max_steps": 100, "stop_on_success": True}
    episodes = []
    for index, seed in enumerate((2, 7)):
        path = tmp_path / f"task-{index}.yaml"
        path.write_text(yaml.safe_dump({**task, "seed": seed}))
        episodes.append({"yaml": str(path), "seed": seed, "max_steps": 100})
    owner = coordinator_module.Coordinator({
        "episodes": episodes, "catalog": str(fixture / "catalog"),
        "runtime_root": str(tmp_path), "interpreter": sys.executable,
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
        assert ".kinex/skill/" in prompt and ".kinex/tool/" in prompt
        assert (kinex_only / ".kinex/tool/controller.py").read_text() == "# Learned controller\n"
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
        (kinex_only / ".kinex/skill/learned.md").write_text("agent-authored skill")
        (kinex_only / ".kinex/memos/controller.md").write_text("Reuse the controller.")
        report = owner.finish(1)
        assert owner.finish(1) == report
        result = verifier.validate_episode(report, seed=2, max_steps=100,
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
        assert (kinex_only / ".kinex/skill/learned.md").read_text() == "agent-authored skill"
        assert (kinex_only / ".kinex/memos/controller.md").read_text() == "Reuse the controller."
        assert (kinex_only / ".kinex/tool/controller.py").is_file()
        connection = read_json(kinex_only / ".kinex/devices/controller/connection.json")
        assert connection["session"] == owner.running.record["session"]
        second = owner.finish(2)
        result = verifier.validate_episode(second, seed=7, max_steps=100,
            journal=owner.private / "episode_02/evidence/journal/actions.jsonl")
        assert not result["success"] and result["steps"] == 0
    finally:
        owner.close()


def test_kinex_resource_migration_does_not_replace_learned_files(tmp_path):
    from rlebench2.agents.kinex_workspace import move_resources

    previous, native = tmp_path / "tools", tmp_path / ".kinex/tool"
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

    from rlebench2.agents.kinex_workspace import move_resources

    previous, native = tmp_path / "tools", tmp_path / ".kinex/tool"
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


def test_generation_uses_real_harbor_loader_and_separates_private_inputs(family, roboenv_project, tmp_path, monkeypatch):
    from rlebench2.runner import job_config

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "roboenv/deployment/1", "backend": "robocasa",
                           "image": "sha256:" + "a" * 64, "legacy_tree_required": False,
                           "mounts": [], "environment": {}})
    import shutil

    # The image export contains public robot facts, with no catalog-level bindings.
    public_catalog = tmp_path / "public-catalog"
    shutil.copytree(roboenv_project / "catalog/robots/robocasa",
                    public_catalog / "robots/robocasa")
    out = tmp_path / "generated"
    generated_tasks = family.generate(
        family.configuration(), family.task_source(),
        public_catalog, deployment, out,
        agent_image="sha256:" + "b" * 64,
    )
    assert not (out / "taskset.json").exists()
    assert len(generated_tasks) == 5
    assert generated_tasks[0]["id"] == "robocasa/OpenFridge"
    from roboenv.tasks.resolve import resolve_task

    assert not (out / "kinex").exists()
    assert not (out / "tasks").exists()
    for entry in generated_tasks:
        assert "harness_paths" not in entry
        generated = out / entry["path"]
        private = generated / "environment/sim"
        first = resolve_task(private / "episode_01.yaml", catalog=private / "catalog")
        assert first.task.id == entry["id"]
        assert first.bindings.backend == "robocasa"
        assert first.bindings.embodiment == "panda_omron"
        assert {device.name for device in first.bindings.devices} >= {
            "arm", "gripper", "camera_left", "camera_right", "camera_wrist",
        }
        assert (first.robot / "bindings.yaml").is_file()
        assert not list((generated / "steps").rglob("bindings.yaml"))
    task = out / generated_tasks[0]["path"]
    assert task.name == "01-open-fridge"
    for index in range(1, 6):
        step = task / f"steps/episode_{index:02d}"
        prompt = (step / "instruction.md").read_text()
        assert prompt == (step / "workdir/instruction.md").read_text()
        assert "${" not in prompt
        assert "Open the fridge door" in prompt
        assert "Solve the task efficiently." in prompt
        assert "episode" not in prompt
        assert "5000 native control steps" in prompt
        assert "It does not report success or failure" in prompt
        assert 'roboenv status --endpoint "$ROBOENV_ENDPOINT" --json' in prompt
        assert 'roboenv stop --endpoint "$ROBOENV_ENDPOINT" --json' in prompt
        assert "Improve existing files in place" in prompt
        assert "memos/" in prompt and "reflections/" not in prompt
        assert prompt == (task / "steps/episode_01/instruction.md").read_text()
        assert "Franka Panda" in prompt and "`arm`" in prompt
        assert not any(name in prompt for name in ("TASK.md", "ENVIRONMENT.md", "AGENTS.md", "CLAUDE.md"))
        assert "harness.md" in prompt and ".kinex" not in prompt
        setup = (step / "workdir/setup.sh").read_text()
        assert "kinex" not in setup and "--harness" not in setup
        assert "python -m rlebench2.workspace\n" in setup
        assert "--agent" not in setup
    loaded = family.validate_task(task)
    assert len(loaded.config.steps) == 5
    assert "/workspace/memos" in loaded.config.artifacts
    assert "/workspace/reflections" not in loaded.config.artifacts
    assert "/workspace/.kinex/skill" in loaded.config.artifacts
    assert "/workspace/.kinex/tool" in loaded.config.artifacts
    assert "/workspace/.kinex/memos" in loaded.config.artifacts
    assert loaded.config.agent.user == "agent"
    assert loaded.config.verifier.user == "root"
    assert loaded.config.environment.docker_image == "sha256:" + "b" * 64
    compose = yaml.safe_load((task / "environment/docker-compose.yaml").read_text())
    assert set(compose["services"]) == {"main", "sim"}
    assert compose["services"]["sim"]["command"][0] == "/opt/bootstrap/bin/python"
    owner_config = read_json(task / "environment/sim/coordinator.json")
    assert owner_config["interpreter"] == "/opt/sim-env/bin/python"
    assert "build" not in compose["services"]["main"]
    assert compose["services"]["main"]["image"] == loaded.config.environment.docker_image
    assert "./sim:/opt/benchmark:ro" not in compose["services"]["main"]["volumes"]
    assert not (task / "environment/Dockerfile").exists()
    assert not (task / "environment/device-support").exists()
    assert not (task / "environment/wheels").exists()
    assert not (task / "environment/sim/harness").exists()
    assert (task / "tests/harness/verify.py").is_file()
    for index in range(1, 6):
        config = yaml.safe_load((task / f"environment/sim/episode_{index:02d}.yaml").read_text())
        assert config["seed"] == index - 1
        assert config["backend_kwargs"]["max_steps"] == 5000
        assert config["backend_kwargs"]["realtime"] is False
    config, env, _ = job_config(out, agent="claude-code", model="provider/test",
                                gpu="2", jobs=tmp_path / "jobs", name="test")
    assert config["tasks"][0]["path"] == str(task)
    assert config["agents"][0]["name"] == "claude-code"
    assert not config["agents"][0]["resume_trajectory"]
    assert env["RLEBENCH_GPU"] == "2"
    selected, _, _ = job_config(out, agent="claude-code", model="provider/test",
                            gpu="2", jobs=tmp_path / "jobs", name="selected",
                            identifiers=["robocasa/OpenFridge"])
    assert [item["path"] for item in selected["tasks"]] == [str(task)]
    with pytest.raises(ValueError, match="Selected task IDs"):
        job_config(out, agent="claude-code", model="provider/test",
                   gpu="2", jobs=tmp_path / "jobs", name="missing", identifiers=["missing"])
    for agent in ("codex", "example.agent:CustomAgent"):
        job, _, _ = job_config(out, agent=agent, model="provider/test",
                               gpu="2", jobs=tmp_path / "jobs", name="test")
        key = "import_path" if ":" in agent else "name"
        assert job["agents"][0][key] == agent
    job, _, _ = job_config(out, agent="kinex", model="openai/test",
                           gpu="2", jobs=tmp_path / "jobs", name="test")
    assert job["tasks"] == config["tasks"]
    assert job["tasks"][0]["path"] == str(task)
    with pytest.raises(ValueError, match="Output exists"):
        family.generate(family.configuration(), "unused", "unused", "unused", out,
                        agent_image="sha256:" + "b" * 64)


def test_verifier_rejects_forged_budget_and_incomplete_journal(family, tmp_path):
    verifier = import_module(family.__package__ + ".harness.verify")
    record = {"valid": True, "seed": 0, "session": "s", "terminal": {
        "seed": 0, "status": {"schema": "roboenv/simulation-status/1", "session": "s",
            "generation": 0, "terminal": True, "success": True, "reason": "success",
            "budget": {"used": 6, "max": 5}},
        "verdict": {"submitted": True, "completed": True, "reward": 1,
                    "budget": {"used": 6, "max": 5}},
    }}
    journal = tmp_path / "journal.jsonl"
    journal.write_text("{}\n")
    with pytest.raises(ValueError, match="accounting"):
        verifier.validate_episode(record, seed=0, max_steps=5, journal=journal)
    for key in ("status", "verdict"):
        record["terminal"][key]["budget"]["used"] = 5
    request = {"request_id": "id", "session": "s", "generation": 0, "op": "devices.call"}
    journal.write_text(json.dumps({"phase": "intent", "request": request}) + "\n")
    with pytest.raises(ValueError, match="unresolved"):
        verifier.validate_episode(record, seed=0, max_steps=5, journal=journal)
