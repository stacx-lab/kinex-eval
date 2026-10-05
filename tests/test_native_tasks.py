"""Native family generation, privacy and authoritative episode evidence contracts."""

import copy
import hashlib
import json
import sys
from importlib import import_module
from pathlib import Path

import pytest
import yaml
from roboenv.tasks.catalog import load_catalog
from roboenv.tasks.resolve import resolve_task

from rlebench2.families import load
from rlebench2.io import read_json, write_json
from rlebench2.native_tasks.evidence import state_hash
from rlebench2.native_tasks.verify import validate_episode

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def libero():
    return load(ROOT, "task02")


@pytest.mark.parametrize("name,backend", [
    ("task02", "libero"), ("task03", "robotwin"), ("task04", "robodojo"), ("task05", "behavior"),
])
@pytest.mark.parametrize("recording", [None, False, True])
def test_native_families_generate_all_steps_and_private_selectors(
        tmp_path, roboenv_project, name, backend, recording):
    family = load(ROOT, name)
    config = family.configuration()
    if recording is not None:
        data = config.as_dict()
        data["environment"]["recording"] = recording
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(data))
        config = family.configuration(path)
    assert config.backend == backend and config.protocol.episodes == 3
    write_json(tmp_path / "deployment.json", {
        "schema": "roboenv/deployment/1", "benchmark_runtime": "rlebench/native-tasks/1", "backend": backend,
        "image": "sha256:" + "a" * 64, "legacy_tree_required": False,
    })
    output = tmp_path / "generated"
    tasks = family.generate(config, family.task_source(), roboenv_project / "catalog",
                            tmp_path / "deployment.json", output, agent_image="sha256:" + "b" * 64)
    assert len(tasks) == len(load_catalog(family.task_source()))
    for entry in tasks:
        directory = output / entry["path"]
        loaded = family.validate_task(directory)
        assert len(loaded.config.steps) == config.protocol.episodes
        assert loaded.config.agent.timeout_sec == config.protocol.safety_timeout_sec
        protocol = read_json(directory / "tests/protocol.json")
        private = directory / "environment/sim"
        owner = read_json(private / "coordinator.json")
        assert protocol["episode_specs"] == owner["episodes"]
        assert protocol["recording"] is owner["recording"] is (recording is True)
        assert protocol["safety_timeout_sec"] == config.protocol.safety_timeout_sec
        assert protocol["realtime"] is False
        assert protocol["memory_retention"] == "retain"
        assert protocol["previous_episode_feedback"] is False
        prompts = []
        for index, spec in enumerate(owner["episodes"]):
            resolved = resolve_task(private / f"episode_{index + 1:02d}.yaml", catalog=private / "catalog")
            assert resolved.task.seed == index
            assert resolved.task.backend_kwargs["max_steps"] == spec["max_steps"]
            assert spec["max_steps"] == config.protocol.task_step_limits.get(
                resolved.task.id, config.environment["max_steps"])
            assert resolved.task.backend_kwargs["stop_on_success"] is True
            assert resolved.task.execution_mode == "stepped"
            if resolved.task.id in config.protocol.instruction_overrides:
                assert spec["instruction_override"] == resolved.task.instruction
            else:
                assert "instruction_override" not in spec
            assert "realtime" not in resolved.task.backend_kwargs
            assert "recording" not in resolved.task.backend_kwargs
            expected_devices = ({"arm", "gripper", "camera", "camera_wrist"} if backend == "libero"
                                else {"left_arm", "right_arm"})
            assert {device.name for device in resolved.bindings.devices} >= expected_devices
            if backend == "libero":
                assert resolved.task.backend_kwargs["init_state_index"] == index
            if backend == "behavior":
                assert resolved.task.backend_kwargs["activity_instance_id"] == index
            elif backend == "robotwin":
                assert resolved.task.backend_kwargs["allow_seed_substitution"] is False
                assert resolved.task.backend_kwargs["embodiment"] == "aloha_agilex"
            prompt = (directory / f"steps/episode_{index + 1:02d}/instruction.md").read_text()
            assert resolved.task.instruction in prompt
            step_unit = "native control steps" if backend == "libero" else "native action frames"
            assert f'{spec["max_steps"]} {step_unit}' in prompt
            assert f"{config.protocol.safety_timeout_sec} seconds" in prompt
            assert "Execution mode is `stepped`" in prompt
            assert "`actions` and `duration_s`" in prompt
            assert "each\naccepted device write advances one control interval" not in prompt
            if backend == "libero":
                assert "Gripper stop" in prompt and "roboenv stop" in prompt
            prompts.append(prompt)
            assert not any(secret in prompt for secret in ("initial_state", "activity_instance_id", "seed", "layout_ids", "${"))
        assert len(set(prompts)) == 1
        compose = yaml.safe_load((directory / "environment/docker-compose.yaml").read_text())
        assert compose["services"]["main"]["volumes"] == ["state:/run/rlebench"]
        assert "native_tasks.coordinator" in " ".join(compose["services"]["sim"]["command"])


@pytest.mark.parametrize("name", ["task01", "task02", "task03", "task04", "task05"])
def test_pre_migration_images_are_rejected_before_generation(tmp_path, name):
    family = load(ROOT, name)
    config = family.configuration()
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "roboenv/deployment/1", "backend": config.backend,
                           "image": "sha256:" + "a" * 64, "legacy_tree_required": False})
    output = tmp_path / "generated"
    with pytest.raises(ValueError, match="rerun rlebench prepare"):
        family.generate(config, family.task_source(), "unused", deployment, output,
                        agent_image="sha256:" + "b" * 64)
    assert not output.exists()


def evidence(name, tmp_path):
    family = load(ROOT, name)
    config = family.configuration()
    task = next(iter(load_catalog(family.task_source()).values()))[0]
    from dataclasses import asdict
    task = config.episode(asdict(task), 0)
    spec = {"task": task, "seed": 0, "max_steps": task["backend_kwargs"]["max_steps"]}
    state = {"fixture": [0.0]}
    digest = state_hash(state)
    init = {"requested_seed": 0}
    environment = {k: v for k, v in task["backend_kwargs"].items() if k != "stop_on_success"}
    if config.backend == "robotwin":
        init.update(effective_seed=0, attempts=[{"seed": 0, "attempt": 0, "success": True}],
                    seed_substitution_allowed=False, task_config="demo_clean",
                    loaded_state_sha256=hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest())
        initial = state
    else:
        initial = {"state": state, "sha256": digest}
        if config.backend == "robodojo":
            init.update(effective_layout=101, layout_ids=[101, 102, 103], layout_config="arx_x5",
                        mode="native_saved_layout", state_sha256=digest)
        else:
            init.update(activity=environment["activity_name"], scene_model=environment["scene_model"],
                        activity_instance_id=0, seed_selects_instance=False, grasping_mode="physical",
                        instance={"split": "train", "sha256": "a" * 64}, loaded_state_sha256=digest)
    budget = {"used": 2, "max": spec["max_steps"], "unit": "action_frames"}
    observation = {"schema": "roboenv/native-device-episode/1", "backend": config.backend,
                   "task": task["id"], "seed": 0, "environment": environment,
                   "initialization": init, "initial_state": initial,
                   "budget": budget, "submitted": True, "native_success": False}
    record = {"valid": True, "seed": 0, "session": "s", "initialization": init,
              "terminal": {"task": task["id"], "seed": 0,
                  "status": {"schema": "roboenv/simulation-status/1", "session": "s", "generation": 0,
                             "terminal": True, "success": False, "reason": "stopped", "budget": budget},
                  "verdict": {"submitted": True, "completed": False, "reward": 0.6, "budget": budget}}}
    request = {"request_id": "r", "session": "s", "generation": 0, "op": "devices.call"}
    journal = tmp_path / "actions.jsonl"
    journal.write_text("".join(json.dumps({"phase": p, "request": request}) + "\n"
                               for p in ("intent", "commit")))
    return record, spec, observation, journal


@pytest.mark.parametrize("name", ["task03", "task04", "task05"])
def test_owner_evidence_partial_reward_and_tampering(name, tmp_path):
    record, spec, observation, journal = evidence(name, tmp_path)
    value = validate_episode(record, spec=spec, journal=journal, observation=observation)
    assert value["success"] is False and value["native_reward"] == 0.6
    for mutation in ("seed", "initial_state", "budget", "success", "identity", "task"):
        bad = copy.deepcopy(observation)
        if mutation == "seed":
            bad["seed"] = 9
        elif mutation == "initial_state":
            bad["initial_state"]["tampered"] = True
            if name != "task03":
                bad["initial_state"]["state"] = {"changed": True}
        elif mutation == "budget":
            bad["budget"]["max"] += 1
        elif mutation == "success":
            bad["native_success"] = True
        elif mutation == "task":
            bad["task"] = spec["task"]["backend_task"]
        else:
            key = {"task03": "effective_seed", "task04": "effective_layout",
                   "task05": "activity_instance_id"}[name]
            bad["initialization"][key] = 999
        with pytest.raises(ValueError):
            validate_episode(record, spec=spec, journal=journal, observation=bad)
    journal.write_text(journal.read_text().splitlines()[0] + "\n")
    with pytest.raises(ValueError, match="unresolved"):
        validate_episode(record, spec=spec, journal=journal, observation=observation)


@pytest.mark.parametrize("name", ["task01", "task02", "task03", "task04", "task05"])
def test_reject_native_metadata_drift(tmp_path, name):
    import shutil
    family = load(ROOT, name)
    source = tmp_path / "source"
    shutil.copytree(family.task_source(), source)
    path = next(source.rglob("task.yaml"))
    value = yaml.safe_load(path.read_text())
    value["robot"] = "different/robot"
    path.write_text(yaml.safe_dump(value))
    with pytest.raises(ValueError, match="native metadata"):
        family.validate_tasks(source)


@pytest.mark.parametrize("reason,success", [("success", True), ("step_limit", False),
                                          ("native_done", False)])
def test_terminal_outcomes_use_completion_independently_of_partial_reward(tmp_path, reason, success):
    record, spec, observation, journal = evidence("task04", tmp_path)
    status = record["terminal"]["status"]
    status.update(reason=reason, success=success)
    record["terminal"]["verdict"]["completed"] = success
    observation["native_success"] = success
    if reason == "step_limit":
        status["budget"]["used"] = spec["max_steps"]
    result = validate_episode(record, spec=spec, journal=journal, observation=observation)
    assert result["success"] is success
    assert result["native_reward"] == 0.6


@pytest.mark.parametrize("change", [
    {"seeds": [0, 0, 0]}, {"seeds": []}, {"activity_instance_ids": [0, 0, 0]},
    {"activity_instance_ids": []}, {"task_step_limits": {"missing": 300}},
])
def test_invalid_native_selectors_fail_before_effects(tmp_path, change):
    family = load(ROOT, "task05")
    data = family.configuration().as_dict()
    data["protocol"].update(change)
    path = tmp_path / "protocol.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        family.configuration(path)


@pytest.mark.parametrize("failure", [None, "budget", "initialization", "export"])
@pytest.mark.parametrize("mode", ["recording", "disabled", "main"])
def test_coordinator_reads_owner_initial_state_without_large_rpc(tmp_path, monkeypatch, failure, mode):
    from types import SimpleNamespace

    from rlebench2.native_tasks import coordinator

    _, spec, observation, _ = evidence("task04", tmp_path)
    native = tmp_path / "run"
    captured = copy.deepcopy(observation)
    if failure == "initialization":
        captured["seed"] += 1
    if mode != "main":
        write_json(native / "evidence/native-initialization.json", captured)
    (native / "server/robot").mkdir(parents=True)
    (native / "server/robot/workspace.yaml").write_text("{}")
    closed = []
    running = SimpleNamespace(record={"directory": str(native), "socket": "owner", "session": "s",
                                      "endpoint": "http://sim:8123"}, close=lambda: closed.append(True))
    def launch(*args, **kwargs):
        assert "instruction_override" not in kwargs
        if mode == "recording":
            assert kwargs.pop("recording") == {}
        assert "recording" not in kwargs and "record_episode" not in kwargs
        return running
    monkeypatch.setattr(coordinator, "launch", launch)

    class Owner:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, op):
            if mode == "main" and op == "observe":
                return captured
            assert op == "simulation.status", "Do not transfer native scene states through RPC"
            return {"capabilities": {"bounded_episodes": True},
                    "budget": {"max": 1 if failure == "budget" else spec["max_steps"]}}

        def devices(self):
            return {"devices": []}

    monkeypatch.setattr(coordinator, "Client", Owner)
    def export(*args):
        if failure == "export":
            raise OSError("Public export failed")

    monkeypatch.setattr(coordinator, "export_documentation", export)
    spec["yaml"] = "episode.yaml"
    config = {"episodes": [spec], "catalog": "catalog", "interpreter": "python", "runtime_root": "runtime"}
    if mode != "main":
        config["recording"] = mode == "recording"
    owner = coordinator.Coordinator(config, tmp_path / "state")
    if failure:
        with pytest.raises((OSError, ValueError, RuntimeError)):
            owner.start_next()
        assert closed == [True] and owner.running is None and owner.index == 0
        assert owner.initializations == []
        assert not (tmp_path / "state/public/current.json").exists()
        return
    owner.start_next()
    assert owner.initializations == [observation["initialization"]]
    assert read_json(native / "evidence/native-initialization.json") == captured
    current = read_json(tmp_path / "state/public/current.json")
    assert set(current) == {"episode", "episodes", "directory", "max_steps"}
    owner.close()


@pytest.mark.parametrize("backend", ["robodojo", "behavior"])
def test_native_image_preparation_requires_existing_license_acceptance(tmp_path, monkeypatch, backend):
    from rlebench2.native_tasks.images import prepare_simulator

    monkeypatch.delenv("OMNI_KIT_ACCEPT_EULA", raising=False)
    monkeypatch.delenv("ROBOENV_BEHAVIOR_ACCEPT_LICENSE", raising=False)
    with pytest.raises(ValueError, match="explicit existing license acceptance"):
        prepare_simulator(tmp_path / "out", backend=backend, project=tmp_path,
                          uv=tmp_path / "uv", tag="unused")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("name", ["task03", "task04", "task05"])
@pytest.mark.parametrize("valid", [True, False])
@pytest.mark.parametrize("usage_complete", [None, True, False])
@pytest.mark.parametrize("mode", ["recording", "disabled", "main", "missing-api"])
def test_native_verifier_advertises_replay_only_for_complete_valid_evidence(
        tmp_path, monkeypatch, name, valid, usage_complete, mode):
    from rlebench2.native_tasks import verify

    record, spec, observation, journal = evidence(name, tmp_path)
    observation.update(commands=[], state={"fixture": 0}, implementation={"fixture": True},
                       control_state={"targets": {}, "gripper_holds": {}})
    if not valid:
        observation["seed"] += 1
    root = tmp_path / "owner"
    private = root / "private/episode_01/evidence"
    filename = "native-initialization.json" if mode == "main" else "native-episode.json"
    if mode == "main":
        observation.update(submitted=False, budget={**observation["budget"], "used": 0})
    write_json(private / filename, observation)
    (private / "journal").mkdir()
    (private / "journal/actions.jsonl").write_text(journal.read_text())
    if mode == "recording":
        api = pytest.importorskip("roboenv.recording")
        directory = private / "recording"
        directory.mkdir()
        write_json(directory / "native-episode.json", observation)
        write_json(directory / "terminal.json", {**record["terminal"],
                                                 "task": spec["task"]["id"], "seed": spec["seed"]})
        (directory / "commands.jsonl").write_text("")
        frame = record["terminal"]["status"]["budget"]["used"]
        (directory / "timeline.jsonl").write_text(json.dumps({"index": 0, "frame": frame}) + "\n")
        write_json(directory / "manifest.json", {
            "schema": api.SCHEMA, "backend": observation["backend"], "task": observation["task"],
            "seed": spec["seed"], "session": record["session"], "generation": 0,
            "playback_kind": "native-command-replay", "complete": True,
            "intermediate_states_recorded": False, "frames": 1, "final_frame": frame, "sealed": True,
            "native_success": False,
            "files": {p.name: api.file_digest(p) for p in directory.iterdir()},
        })
    else:
        monkeypatch.setitem(sys.modules, "roboenv.recording", None)
    config, output = tmp_path / "protocol.json", tmp_path / "verifier"
    write_json(config, {"episodes": 2, "episode_specs": [spec, spec],
                        "recording": mode in {"recording", "missing-api"}})
    argv = ["verify", "1", "--root", str(root), "--out", str(output), "--config", str(config)]
    if usage_complete is not None:
        argv.extend(["--require-complete-usage", "--usage-pause-file", str(tmp_path / "pause.json")])
        values = {"response_ids_complete": True, "audit_complete": usage_complete,
                  "input_tokens": 10, "output_tokens": 2,
                  "cached_input_tokens": 0, "reasoning_output_tokens": 0}
        monkeypatch.setattr(verify, "load_usage", lambda _: values)
    monkeypatch.setattr("sys.argv", argv)
    monkeypatch.setattr(verify, "stop_agent_processes", lambda: None)
    monkeypatch.setattr(verify, "snapshot", lambda *args: None)
    operations = []
    def command(root, operation, episode):
        operations.append(operation)
        return record
    monkeypatch.setattr(verify, "owner_command", command)
    passed = valid and usage_complete is not False
    assert verify.main() == (0 if passed else 1)
    assert ("advance" in operations) is passed
    assert read_json(output / "episode.json")["valid"] is valid
    if usage_complete is False:
        assert read_json(output / "reward.json")["valid"] == 0
        assert (tmp_path / "pause.json").is_file()
    recording = read_json(output / "artifacts.json")["recording"]
    if mode in {"disabled", "main"}:
        assert recording == {"enabled": False}
        return
    if mode == "missing-api":
        assert recording["enabled"] and not recording["complete"]
        assert "ModuleNotFoundError" in recording["error"]
        return
    assert recording["complete"] is valid
    assert recording["replay_supported"] is valid
    assert recording["video_available"] is False
    assert recording["playback_kind"] == "native-command-replay"


@pytest.mark.parametrize("value", ["false", 0, {}, None])
def test_recording_switch_requires_boolean(tmp_path, family, value):
    data = family.configuration().as_dict()
    data["environment"]["recording"] = value
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError, match="environment.recording must be a boolean"):
        family.configuration(path)


@pytest.mark.parametrize("failure", ["archive", "timeout"])
def test_artifact_failure_preserves_saved_native_verdict(tmp_path, monkeypatch, failure):
    import signal
    import tarfile
    import time

    from rlebench2 import recording
    from rlebench2.native_tasks import verify

    record, spec, observation, journal = evidence("task04", tmp_path)
    record["terminal"]["status"].update(success=True, reason="success")
    record["terminal"]["verdict"].update(completed=True, reward=1.0)
    observation["native_success"] = True
    root, output = tmp_path / "owner", tmp_path / "output"
    private = root / "private/episode_01/evidence"
    write_json(private / "native-episode.json", observation)
    (private / "journal").mkdir()
    (private / "journal/actions.jsonl").write_bytes(journal.read_bytes())
    config = tmp_path / "protocol.json"
    write_json(config, {"episodes": 1, "episode_specs": [spec], "recording": True})
    monkeypatch.setattr(sys, "argv", ["verify", "1", "--root", str(root), "--out", str(output),
                                      "--config", str(config)])
    monkeypatch.setattr(verify, "stop_agent_processes", lambda: None)
    monkeypatch.setattr(verify, "snapshot", lambda *args: None)
    monkeypatch.setattr(verify, "owner_command", lambda *args: record)
    monkeypatch.setattr(recording, "recording_status", lambda _: {"complete": True})
    def add(*args, **kwargs):
        if failure == "timeout":
            time.sleep(10)
        raise OSError("Archive storage unavailable")
    monkeypatch.setattr(tarfile.TarFile, "add", add)
    def export(evidence, destination, **kwargs):
        assert read_json(output / "episode.json")["success"] is True
        assert read_json(output / "reward.json") == {"reward": 1.0, "valid": 1.0}
        return recording.export_evidence(evidence, destination, timeout=0.05, **kwargs)
    monkeypatch.setattr(verify, "export_evidence", export)
    handler = signal.getsignal(signal.SIGALRM)
    assert verify.main() == 0
    assert read_json(output / "episode.json")["valid"] is True
    assert read_json(output / "reward.json") == {"reward": 1.0, "valid": 1.0}
    artifacts = read_json(output / "artifacts.json")
    assert not artifacts["evidence"]["complete"]
    assert ("TimeoutError" if failure == "timeout" else "OSError") in artifacts["evidence"]["error"]
    assert not artifacts["recording"]["replay_supported"]
    assert not (output / "evidence.tar.gz").exists()
    assert (output / "evidence.tar.gz.partial").exists()
    assert signal.getsignal(signal.SIGALRM) == handler
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


@pytest.mark.parametrize("name", ["task01", "task02", "task03", "task04", "task05"])
def test_protocol_rejects_ambiguous_budget_and_seed_sequences(name, tmp_path):
    family = load(ROOT, name)
    data = family.configuration().as_dict()
    for change in ({"episodes": 0}, {"seeds": [0]}, {"seeds": [0] * data["protocol"]["episodes"]},
                   {"safety_timeout_sec": float("nan")}):
        path = tmp_path / "config.yaml"
        altered = {**data, "protocol": {**data["protocol"], **change}}
        path.write_text(yaml.safe_dump(altered))
        with pytest.raises(ValueError):
            family.configuration(path)


@pytest.mark.parametrize("seeds,selection", [
    (None, "all"),
    ([2, 7], ["robocasa/LoadCondimentsInFridge", "robocasa/FilterMicrowavableItem"]),
])
def test_generation_uses_real_harbor_loader_and_separates_private_inputs(
        family, roboenv_project, tmp_path, monkeypatch, seeds, selection):
    from rlebench2.runner import job_config

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "roboenv/deployment/1", "benchmark_runtime": "rlebench/native-tasks/1", "backend": "robocasa",
                           "image": "sha256:" + "a" * 64, "legacy_tree_required": False,
                           "mounts": [], "environment": {}})
    import shutil

    # The image export contains public robot facts, with no catalog-level bindings.
    public_catalog = tmp_path / "public-catalog"
    shutil.copytree(roboenv_project / "catalog/robots/robocasa",
                    public_catalog / "robots/robocasa")
    benchmark = family.configuration()
    if seeds is not None:
        settings = benchmark.as_dict()
        settings["selection"] = selection
        settings["protocol"].update(episodes=len(seeds), seeds=seeds)
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.safe_dump(settings))
        benchmark = family.configuration(config_path)
    out = tmp_path / "generated"
    generated_tasks = family.generate(
        benchmark, family.task_source(),
        public_catalog, deployment, out,
        agent_image="sha256:" + "b" * 64,
    )
    assert not (out / "taskset.json").exists()
    assert len(generated_tasks) == (len(load_catalog(family.task_source()))
                                    if selection == "all" else len(selection))
    assert generated_tasks[0]["id"] == "robocasa/LoadCondimentsInFridge"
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
    assert task.name == "01-load-condiments-in-fridge"
    for index in range(1, benchmark.protocol.episodes + 1):
        step = task / f"steps/episode_{index:02d}"
        prompt = (step / "instruction.md").read_text()
        assert prompt == (step / "workdir/instruction.md").read_text()
        assert "${" not in prompt
        assert yaml.safe_load((task / "environment/sim/episode_01.yaml").read_text())["instruction"] in prompt
        assert "Solve the task efficiently." in prompt
        assert "previous-result" not in prompt
        assert "20000 native control steps" in prompt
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
    assert len(loaded.config.steps) == benchmark.protocol.episodes
    protocol = read_json(task / "tests/protocol.json")
    assert protocol["episodes"] == benchmark.protocol.episodes
    assert protocol["seeds"] == list(benchmark.protocol.seeds)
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
    assert "rlebench2.native_tasks.verify" in (task / "tests/verify.py").read_text()
    for index, seed in enumerate(benchmark.protocol.seeds, 1):
        config = yaml.safe_load((task / f"environment/sim/episode_{index:02d}.yaml").read_text())
        assert config["seed"] == seed
        assert config["backend_kwargs"]["max_steps"] == 20000
        assert config["execution_mode"] == "stepped"
        assert "realtime" not in config["backend_kwargs"]
    config, env, _ = job_config(out, agent="claude-code", model="provider/test",
                                gpu="2", jobs=tmp_path / "jobs", name="test")
    assert config["tasks"][0]["path"] == str(task)
    assert config["agents"][0]["name"] == "claude-code"
    assert not config["agents"][0]["resume_trajectory"]
    assert env["RLEBENCH_GPU"] == "2"
    selected, _, _ = job_config(out, agent="claude-code", model="provider/test",
                            gpu="2", jobs=tmp_path / "jobs", name="selected",
                            identifiers=["robocasa/LoadCondimentsInFridge"])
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


def test_verifier_rejects_forged_budget_and_incomplete_journal(tmp_path):
    verifier = import_module("rlebench2.native_tasks.verify")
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
        verifier.validate_episode(record, spec={"seed": 0, "max_steps": 5, "task": {"backend": "robocasa"}}, journal=journal)
    for key in ("status", "verdict"):
        record["terminal"][key]["budget"]["used"] = 5
    request = {"request_id": "id", "session": "s", "generation": 0, "op": "devices.call"}
    journal.write_text(json.dumps({"phase": "intent", "request": request}) + "\n")
    with pytest.raises(ValueError, match="unresolved"):
        verifier.validate_episode(record, spec={"seed": 0, "max_steps": 5, "task": {"backend": "robocasa"}}, journal=journal)


@pytest.mark.parametrize("change", [
    {"initial_state_indices": [0] * 5}, {"initial_state_indices": [0, 1]},
    {"initial_state_indices": [0, 1, 2, 3, True]}, {"safety_timeout_sec": 0},
    {"task_step_limits": {"libero/10_5": 5}},
])
def test_invalid_libero_protocol(libero, tmp_path, change):
    value = libero.configuration().as_dict()
    value["protocol"].update(change)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(value))
    with pytest.raises(ValueError):
        libero.configuration(path)


def libero_owner_record(tmp_path):
    init = {"suite": "libero_10", "task_id": 3, "init_state_index": 2,
            "seed": 2, "task_order_index": 0, "control_frequency_hz": 20, "max_steps": None,
            "controller": "JOINT_POSITION/set_qpos", "initialization_frames": 5}
    budget = {"used": 6585, "max": None}
    record = {"valid": True, "seed": 2, "session": "s", "initialization": {
        **init, **{k: "a" * 64 for k in ("bddl_sha256", "init_state_sha256", "loaded_state_sha256")}},
        "terminal": {"seed": 2,
            "status": {"schema": "roboenv/simulation-status/1", "session": "s", "generation": 0,
                       "terminal": True, "success": True, "reason": "success", "budget": budget},
            "verdict": {"submitted": True, "completed": True, "reward": 1.0, "budget": budget}}}
    request = {"request_id": "r", "session": "s", "generation": 0, "op": "devices.call"}
    journal = tmp_path / "actions.jsonl"
    journal.write_text("".join(json.dumps({"phase": p, "request": request}) + "\n"
                               for p in ("intent", "commit")))
    return record, init, journal


def test_verifier_unlimited_steps_and_native_identity(libero, tmp_path):
    verify = import_module("rlebench2.native_tasks.verify").validate_episode
    record, init, journal = libero_owner_record(tmp_path)
    spec = {"seed": 2, "max_steps": None, "task": {"backend": "libero", "backend_kwargs": {
        "suite_name": init["suite"], "task_id": init["task_id"], "init_state_index": init["init_state_index"]}}}
    assert verify(record, spec=spec, journal=journal)["success"]
    for mutation in ("init", "budget", "reason", "success", "hash"):
        bad = copy.deepcopy(record)
        if mutation == "init":
            bad["initialization"]["init_state_index"] = 0
        elif mutation == "budget":
            bad["terminal"]["status"]["budget"]["max"] = 10000
        elif mutation == "reason":
            bad["terminal"]["status"].update(reason="step_limit", success=False)
            bad["terminal"]["verdict"].update(completed=False, reward=0.0)
        elif mutation == "success":
            bad["terminal"]["verdict"]["completed"] = False
        else:
            del bad["initialization"]["loaded_state_sha256"]
        with pytest.raises(ValueError):
            verify(bad, spec=spec, journal=journal)
    journal.write_text(journal.read_text().splitlines()[0] + "\n")
    with pytest.raises(ValueError, match="unresolved"):
        verify(record, spec=spec, journal=journal)


def test_owner_finish_uses_initialization_captured_before_stop(tmp_path, monkeypatch):
    from types import SimpleNamespace

    module = import_module("rlebench2.native_tasks.coordinator")
    evidence = tmp_path / "native/evidence"
    write_json(evidence / "terminal.json", {"status": {"terminal": True}})
    (evidence / "recording").mkdir()
    states = evidence / "recording/states.f64"
    states.write_bytes(b"retained recording")
    inode = states.stat().st_ino
    owner = module.Coordinator({"episodes": [{"seed": 0}]}, tmp_path / "state")
    owner.index = 1
    owner.initializations = [{"suite": "libero_10", "init_state_index": 0}]
    owner.running = SimpleNamespace(record={"directory": str(evidence.parent), "socket": "s",
                                           "session": "session"}, close=lambda: None)

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, operation):
            assert operation == "simulation.stop", "A stopped worker cannot serve observe"

    monkeypatch.setattr(module, "Client", Client)
    result = owner.finish(1)
    assert result["valid"] and result["initialization"]["init_state_index"] == 0
    retained = owner.private / "episode_01/evidence/recording/states.f64"
    assert retained.read_bytes() == b"retained recording" and retained.stat().st_ino == inode
    assert owner.finish(1) == result
