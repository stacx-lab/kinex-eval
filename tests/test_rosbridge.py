"""rosbridge provider contracts without GPU simulators or paid model requests."""

import copy
import json
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from rlebench2 import family_loader
from rlebench2.agent_adapters.kinex.instructions import adapt_instruction
from rlebench2.io import write_json
from rlebench2.roboenv import catalog
from rlebench2.task_harness import RUNTIME_SCHEMA
from rlebench2.task_harness.generation import generate
from rlebench2.task_harness.ros_runtime import launch_options, validate_catalog, validate_episode
from rlebench2.task_harness.ros_security import create, device_permissions

ROOT = Path(__file__).resolve().parents[1]
ROS = ROOT / "third_party/rosbridge"


def test_optional_runtime_extension_keeps_the_native_protocol(tmp_path, monkeypatch):
    from dataclasses import replace

    from rlebench2.extensions import load

    seen = []
    class Extension:
        def __init__(self, options):
            assert options == {"method": "B2"}

        def instruction(self, text, spec):
            seen.append(spec["max_steps"])
            return text + "\nUse the external executor.\n"

        def configure_task(self, compose):
            compose["services"]["sim"]["environment"]["EXTENSION_TEST"] = "enabled"

    monkeypatch.setitem(sys.modules, "rle_extension_test", SimpleNamespace(Adapter=Extension))
    extension = {"adapter": "rle_extension_test:Adapter", "options": {"method": "B2"}}
    assert isinstance(load(extension), Extension)
    family = family_loader.load(ROOT, "task02")
    original = family.configuration().with_provider("rosbridge")
    benchmark = replace(original, extension=extension)
    assert benchmark.protocol == original.protocol and benchmark.environment == original.environment
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "rosbridge/deployment/1", "backend": "libero",
                           "image": "sha256:" + "1" * 64, "legacy_tree_required": False,
                           "mounts": [], "benchmark_runtime": RUNTIME_SCHEMA})
    output = tmp_path / "tasks"
    generate(benchmark, family.task_source(), tmp_path, deployment, output,
             identifiers=["libero/libero-spatial-01"], agent_image="sha256:" + "2" * 64)
    protocol = json.loads((next(output.iterdir()) / "tests/protocol.json").read_text())
    assert protocol["extension"] == extension
    assert protocol["episode_specs"][0]["max_steps"] == 605
    assert protocol["episode_specs"][0]["seed"] == 0
    assert seen == [605]


def test_custom_episode_adapter_preserves_the_requested_job_name(tmp_path, monkeypatch):
    from rlebench2.runner import job_config

    class Adapter:
        SUPPORTS_EPISODE_INSTRUCTIONS = True

        @staticmethod
        def configure_request_policy(options, policy):
            return options

    monkeypatch.setitem(sys.modules, "rle_agent_test", SimpleNamespace(Controller=Adapter))
    task = tmp_path / "tasks/one"
    (task / "tests").mkdir(parents=True)
    (task / "task.toml").write_text('[metadata]\ntask_id = "test/task"\n')
    write_json(task / "tests/protocol.json", {"episode_specs": [{"instruction_template": {}}]})
    job, _, _ = job_config(task.parent, agent="rle_agent_test:Controller", model="local/frozen",
                           gpu="0", jobs=tmp_path / "jobs", name="requested-job-name")
    assert job["job_name"] == "requested-job-name"
    assert job["agents"][0]["import_path"] == "rle_agent_test:Controller"


def test_regeneration_retains_frozen_extension_and_rejects_replacement(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from dataclasses import replace

    from rlebench2 import artifacts, cli, prepare, tasksets

    monkeypatch.setitem(sys.modules, "rle_extension_test", SimpleNamespace(Adapter=lambda options: options))
    extension = {"adapter": "rle_extension_test:Adapter", "options": {"method": "B2"}}
    family = family_loader.load(ROOT, "task02")
    benchmark = replace(family.configuration().with_provider("rosbridge"), extension=extension)
    receipt = tmp_path / "prepared.json"
    write_json(receipt, {"provider": "rosbridge", "benchmark_config": benchmark.as_dict()})
    seen = []
    def generate(root, family, prepared, current, **kwargs):
        seen.append(current)
        return {"taskset": str(tmp_path / "tasks")}
    monkeypatch.setattr(prepare, "generate_tasks", generate)
    monkeypatch.setattr(artifacts, "operation_lock", lambda root: nullcontext())
    monkeypatch.setattr(tasksets, "discover", lambda path: [])
    args = cli.parser().parse_args(["--repo", str(ROOT), "generate", "task02", "--prepared", str(receipt)])
    cli.execute(args)
    assert seen[0].extension == extension and seen[0].protocol == benchmark.protocol
    assert json.loads(receipt.read_text())["benchmark_config"] == benchmark.as_dict()
    args.config = ROOT / "tasks/task02/manifest.yaml"
    with pytest.raises(ValueError, match="extension changed"):
        cli.execute(args)
    assert len(seen) == 1


@pytest.mark.parametrize(("name", "count"), [
    ("task02", 40), ("task03", 50), ("task04", 42), ("task12", 400)])
def test_rosbridge_generates_curated_families_without_changing_protocol(tmp_path, name, count):
    family = family_loader.load(ROOT, name)
    original = family.configuration()
    benchmark = original.with_provider("rosbridge")
    assert benchmark.protocol == original.protocol
    assert benchmark.environment == original.environment
    tasks = catalog(family.task_source(), benchmark)
    assert len(tasks) == count
    available = tmp_path / "source"
    available.mkdir()
    entries = [{"id": task["id"], "robot": task["robot"],
                "task_config": task["backend_kwargs"].get("task_config"), "native_task":
                task["backend_kwargs"].get("task_name", task["id"].split("/", 1)[1])}
               for task, _ in tasks]
    write_json(available / "tasks.json", entries)
    validate_catalog(family.task_source(), benchmark, available)
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "rosbridge/deployment/1", "backend": benchmark.backend,
                           "image": "sha256:" + "1" * 64, "legacy_tree_required": False,
                           "mounts": [], "benchmark_runtime": RUNTIME_SCHEMA})
    output = tmp_path / "tasks"
    generated = generate(benchmark, family.task_source(), tmp_path / "catalog", deployment,
                         output, agent_image="sha256:" + "2" * 64)
    assert len(generated) == count
    for task, source in tasks:
        directory = output / source.parent.name
        protocol = json.loads((directory / "tests/protocol.json").read_text())
        spec = protocol["episode_specs"][0]
        assert spec["seed"] == original.protocol.task_seeds.get(task["id"], original.protocol.seeds)[0]
        options = launch_options(spec, recording=tmp_path / "recording")
        assert options["max_steps"] == spec["max_steps"] - (5 if name == "task02" else 0)
        assert options["record_final_frame"] is True
        assert options["record_sync"] is True
        assert options["spectator_width"] == (720 if name == "task02" else 960)
        compose = yaml.safe_load((directory / "environment/docker-compose.yaml").read_text())
        env = compose["services"]["main"]["environment"]
        assert env["ROS_SECURITY_STRATEGY"] == "Enforce"
        assert env["RMW_IMPLEMENTATION"] == "rmw_cyclonedds_cpp"
        assert "ROBOENV_ENDPOINT" not in env
        prompt = adapt_instruction((directory / "steps/episode_01/instruction.md").read_text())
        assert "roboenv stop" not in prompt and "roboenv describe" not in prompt
        assert "JointTrajectory" in prompt and "`.kinex/tools/`" in prompt
        assert tomllib.loads((directory / "task.toml").read_text())["metadata"]["provider"] == "rosbridge"


def test_rosbridge_rejects_unsupported_initial_state_and_provider():
    from dataclasses import replace

    original = family_loader.load(ROOT, "task02").configuration()
    original = replace(original, protocol=replace(original.protocol, initial_state_indices=(1,)))
    with pytest.raises(ValueError, match="index 0"):
        original.with_provider("rosbridge")
    with pytest.raises(ValueError, match="provider"):
        family_loader.load(ROOT, "task01").configuration().with_provider("rosbridge")
    with pytest.raises(ValueError, match="provider"):
        family_loader.load(ROOT, "task08").configuration().with_provider("rosbridge")


def native_record(tmp_path):
    family = family_loader.load(ROOT, "task02")
    benchmark = family.configuration().with_provider("rosbridge")
    task = catalog(family.task_source(), benchmark)[0][0]
    spec = {"task": benchmark.episode(task, 0), "seed": 0, "max_steps": 605, "provider": "rosbridge"}
    outcome = {"episode": 0, "task": "libero-10-01", "seed": 0, "step": 600,
               "max_steps": 600, "time_s": 30., "success": False, "reward": 0.,
               "done": True, "reason": "max_steps"}
    initial = {"episode": 0, "task": "libero-10-01", "seed": 0, "max_steps": 600,
               "period_s": .05, "metadata": {"initialization": {
                   "init_state_index": 0, "initialization_frames": 5}}}
    record = {"valid": True, "seed": 0, "session": "native", "initialization": initial,
              "terminal": {"id": "native", "episodes": [outcome]}}
    journal = tmp_path / "episode-results.jsonl"
    journal.write_text(json.dumps(outcome) + "\n")
    return record, spec, journal


def test_rosbridge_native_failure_is_valid_and_counts_initialization(tmp_path):
    record, spec, journal = native_record(tmp_path)
    result = validate_episode(record, spec=spec, journal=journal)
    assert result["success"] is False
    assert result["steps"] == result["step_limit"] == 605
    assert result["reason"] == "step_limit"


@pytest.mark.parametrize("field,value", [("seed", 1), ("max_steps", 601),
                                         ("step", 599), ("time_s", 31.),
                                         ("task", "other"), ("reason", "reset")])
def test_rosbridge_rejects_inconsistent_native_outcomes(tmp_path, field, value):
    record, spec, journal = native_record(tmp_path)
    outcome = record["terminal"]["episodes"][0]
    outcome[field] = value
    journal.write_text(json.dumps(outcome) + "\n")
    with pytest.raises(ValueError):
        validate_episode(record, spec=spec, journal=journal)


def test_rosbridge_reset_is_not_another_benchmark_attempt(tmp_path):
    record, spec, journal = native_record(tmp_path)
    duplicate = copy.deepcopy(record["terminal"]["episodes"][0])
    duplicate["episode"] = 1
    record["terminal"]["episodes"].append(duplicate)
    journal.write_text("".join(json.dumps(v) + "\n" for v in record["terminal"]["episodes"]))
    with pytest.raises(ValueError, match="reset"):
        validate_episode(record, spec=spec, journal=journal)


def test_rosbridge_rejects_a_different_native_control_frequency(tmp_path):
    record, spec, journal = native_record(tmp_path)
    record["initialization"]["period_s"] = .1
    record["terminal"]["episodes"][0]["time_s"] = 60.
    journal.write_text(json.dumps(record["terminal"]["episodes"][0]) + "\n")
    with pytest.raises(ValueError, match="clock"):
        validate_episode(record, spec=spec, journal=journal)


def test_rosbridge_security_signs_only_public_device_permissions(tmp_path):
    profiles = [{"operations": {
        "time": {"endpoint": "/clock", "transport": "topic", "direction": "output"},
        "wait": {"endpoint": "/world/wait", "transport": "service", "direction": "input"},
        "reset": {"endpoint": "/world/reset", "transport": "service", "direction": "input"},
    }}]
    publish, subscribe = device_permissions(profiles)
    assert "rq/world/waitRequest" in publish and "rt/clock" in subscribe
    assert not any("reset" in value or "spectator" in value or "world/get_parameters" in value
                   for value in publish | subscribe)
    private, public = tmp_path / "private", tmp_path / "public"
    env = create(private, public, profiles)
    assert env["ROS_SECURITY_ENCLAVE_OVERRIDE"] == "/owner"
    assert not (public / "enclaves/owner").exists()
    assert not list(public.rglob("ca.key"))
    enclave = public / "enclaves/agent"
    verified = subprocess.run(["openssl", "smime", "-verify", "-in", str(enclave / "permissions.p7s"),
                               "-CAfile", str(enclave / "permissions_ca.cert.pem")],
                              capture_output=True, text=True, check=True)
    xml = ET.fromstring(verified.stdout[verified.stdout.index("<dds>"):])
    assert xml.findtext("permissions/grant/default") == "DENY"


def test_rosbridge_companion_catalog_covers_all_selected_tasks(tmp_path):
    if not (ROS / "pixi.lock").exists():
        pytest.skip("requires the rosbridge companion")
    for name in ("task02", "task03", "task04"):
        family = family_loader.load(ROOT, name)
        benchmark = family.configuration().with_provider("rosbridge")
        data = tomllib.loads((ROS / f"simulators/{benchmark.backend}/tasks.toml").read_text())
        write_json(tmp_path / "tasks.json", data["tasks"])
        validate_catalog(family.task_source(), benchmark, tmp_path)


def test_rosbridge_coordinator_projects_public_devices_and_preserves_native_evidence(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from rosbridge.runs import api

    from rlebench2.agent_adapters.kinex.workspace import prepare
    from rlebench2.io import read_json
    from rlebench2.task_harness.coordinator import Coordinator
    from rlebench2.task_harness.instructions import MARKER

    record, spec, journal = native_record(tmp_path)
    goal = spec["task"]["instruction"]
    spec["instruction_template"] = {"policy": "native", "bindings": {}, "prompt": MARKER + goal}
    write_json(tmp_path / "episode-initialization.json", record["initialization"])
    managed = {"id": "native", "run_file": str(tmp_path / "run.json"),
               "state": "stopped", "exit_code": 0}
    calls = []

    def launch(task, **kwargs):
        import os

        assert os.environ["ROS_SECURITY_ENCLAVE_OVERRIDE"] == "/owner"
        calls.append((task, kwargs["options"]))
        return managed, SimpleNamespace(wait=lambda **_: 0)

    monkeypatch.setattr(api, "launch", launch)
    monkeypatch.setattr(api, "stop", lambda *_, **__: managed)
    monkeypatch.setattr(api, "judge", lambda *_, **__: record["terminal"])
    coordinator = Coordinator({"provider": "rosbridge", "runtime_root": str(ROS),
                               "episodes": [spec]}, tmp_path / "state")
    coordinator.start_next()
    workspace = tmp_path / "workspace"
    (workspace / ".kinex/python").mkdir(parents=True)
    (workspace / ".kinex/python/receipt").write_text("prepared")
    (workspace / "instruction.md").write_text(goal)
    info = prepare(coordinator.public, workspace)
    assert info["provider"] == "rosbridge" and "seed" not in info
    assert (workspace / ".kinex/python/receipt").read_text() == "prepared"
    assert read_json(workspace / ".kinex/kinex.json")["python"]["provider"] == "ros-jazzy"
    for path in (workspace / ".kinex/devices").glob("*/profile.yaml"):
        assert "reset" not in yaml.safe_load(path.read_text())["operations"]
    result = coordinator.finish(1)
    assert result["valid"] and calls[0][1]["max_steps"] == 600
    retained = coordinator.private / "episode_01/evidence/episode-results.jsonl"
    assert retained.read_bytes() == journal.read_bytes()
    assert (retained.parent / "instruction.json").is_file()
    assert validate_episode(result, spec=spec, journal=retained)["success"] is False
    coordinator.close()


def test_rosbridge_recording_checks_decoded_frames_and_preserves_drop_count(tmp_path):
    from rlebench2.task_harness.ros_recording import recording_status

    if not all(shutil.which(name) for name in ("ffmpeg", "ffprobe")):
        pytest.skip("requires FFmpeg")
    video = tmp_path / "spectator.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=32x32:rate=10",
                    "-frames:v", "3", "-c:v", "libx264", "-threads", "1", str(video)], check=True)
    manifest = {"schema": "rosbridge/recording/1", "state": "complete", "views": {
        "front": {"received": 5, "dropped": 2, "segments": [{"file": video.name,
                    "frames": 3, "width": 32, "height": 32, "fps": 10}]}}}
    write_json(tmp_path / "recording.json", manifest)
    result = recording_status(tmp_path, required_views=("front",))
    assert result["complete"] and result["encoder_queue_drops"] == 2
    assert result["lossless"] is False
    assert not recording_status(tmp_path, required_views=("missing",))["complete"]
    manifest["views"]["front"]["segments"][0]["frames"] = 4
    write_json(tmp_path / "recording.json", manifest)
    assert not recording_status(tmp_path)["complete"]
    video.write_bytes(b"truncated")
    assert not recording_status(tmp_path)["complete"]
