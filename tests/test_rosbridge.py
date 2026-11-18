"""rosbridge provider contracts without GPU simulators or paid model requests."""

import copy
import json
import os
import shutil
import subprocess
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

from rlebench2 import family_loader
from rlebench2.agent_adapters.kinex.instructions import adapt_instruction
from rlebench2.io import write_json
from rlebench2.task_harness import RUNTIME_SCHEMA
from rlebench2.task_harness.catalog import catalog
from rlebench2.task_harness.generation import generate
from rlebench2.task_harness.ros_runtime import launch_options, validate_catalog, validate_episode
from rlebench2.task_harness.ros_security import create, device_permissions

ROOT = Path(__file__).resolve().parents[1]
ROS = Path(os.environ.get("ROSBRIDGE_PROJECT", ROOT / "third_party/rosbridge"))
FAMILIES = {"task01": 10, "task02": 40, "task03": 50, "task04": 42, "task05": 10}
PERIODS = {"robocasa": .05, "libero": .05, "robotwin": .04, "robodojo": .04, "behavior": 1 / 30}


def inventory(tasks, path):
    entries = [{"id": task["id"], "robot": task["robot"], "native_task": task["id"].split("/", 1)[1]}
               for task, _ in tasks]
    write_json(path / "tasks.json", entries)
    return {entry["id"]: entry for entry in entries}


def test_regeneration_preserves_the_prepared_protocol(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from dataclasses import replace

    from rlebench2 import artifacts, cli, prepare, tasksets

    family = family_loader.load(ROOT, "task02")
    original = family.configuration()
    benchmark = replace(original, protocol=replace(original.protocol, seeds=(7,)))
    receipt = tmp_path / "prepared.json"
    write_json(receipt, {"provider": "rosbridge", "benchmark_config": benchmark.as_dict()})
    seen = []

    def generate(root, family, prepared, current, **kwargs):
        seen.append(current)
        return {"taskset": str(tmp_path / "tasks")}

    monkeypatch.setattr(prepare, "generate_tasks", generate)
    monkeypatch.setattr(artifacts, "operation_lock", lambda root: nullcontext())
    monkeypatch.setattr(tasksets, "discover", lambda path: [])
    args = cli.parser().parse_args(["--repo", str(ROOT), "generate", "task02",
                                    "--prepared", str(receipt)])
    cli.execute(args)
    assert seen[0].protocol.seeds == (7,)


@pytest.mark.parametrize(("name", "count"), FAMILIES.items())
def test_rosbridge_generates_curated_families(tmp_path, name, count):
    family = family_loader.load(ROOT, name)
    benchmark = family.configuration()
    tasks = catalog(family.task_source(), benchmark)
    assert len(tasks) == count
    natives = inventory(tasks, tmp_path)
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "rosbridge/deployment/1", "backend": benchmark.backend,
                           "image": "sha256:" + "1" * 64, "legacy_tree_required": False,
                           "mounts": [], "benchmark_runtime": RUNTIME_SCHEMA})
    output = tmp_path / "tasks"
    generated = generate(benchmark, family.task_source(), tmp_path, deployment,
                         output, agent_image="sha256:" + "2" * 64)
    assert len(generated) == count
    for task, source in tasks:
        directory = output / source.parent.name
        protocol = json.loads((directory / "tests/protocol.json").read_text())
        spec = protocol["episode_specs"][0]
        assert spec["task"] == task and spec["native_task"] == natives[task["id"]]["native_task"]
        assert spec["seed"] == benchmark.seeds(task["id"])[0]
        assert spec["max_steps"] == benchmark.max_steps(task["id"])
        options = launch_options(spec, recording=tmp_path / "recording")
        assert options["max_steps"] == spec["max_steps"]
        assert options["randomize"] is (name != "task02")
        assert options["record_final_frame"] is True and options["record_sync"] is True
        assert options["record_size"] == ("720x720" if name == "task02" else "960x720")
        compose = yaml.safe_load((directory / "environment/docker-compose.yaml").read_text())
        env = compose["services"]["main"]["environment"]
        assert env["ROS_SECURITY_STRATEGY"] == "Enforce"
        assert env["RMW_IMPLEMENTATION"] == "rmw_cyclonedds_cpp"
        assert compose["services"]["sim"]["healthcheck"]["retries"] == (420 if name == "task05" else 180)
        prompt = adapt_instruction((directory / "steps/episode_01/instruction.md").read_text())
        assert "JointTrajectory" in prompt and "`.kinex/tools/`" in prompt
        assert tomllib.loads((directory / "task.toml").read_text())["metadata"]["provider"] == "rosbridge"


def test_rosbridge_requires_the_curated_robot(tmp_path):
    family = family_loader.load(ROOT, "task01")
    benchmark = family.configuration()
    tasks = catalog(family.task_source(), benchmark)
    inventory(tasks, tmp_path)
    entries = json.loads((tmp_path / "tasks.json").read_text())
    entries[0]["robot"] = "robocasa/other"
    write_json(tmp_path / "tasks.json", entries)
    with pytest.raises(ValueError, match="curated task/robot"):
        validate_catalog(family.task_source(), benchmark, tmp_path)


INITIALIZATION = {
    "robocasa": {},
    "libero": {"init_state_index": 0, "initialization_frames": 5},
    "robotwin": {"requested_seed": 0, "expert_plan_success": True},
    "robodojo": {"requested_seed": 0, "effective_layout": 7, "layout_ids": [7, 8]},
    "behavior": {"requested_seed": 0, "instance": 3},
}


def native_record(tmp_path, name="task02"):
    family = family_loader.load(ROOT, name)
    benchmark = family.configuration()
    task = catalog(family.task_source(), benchmark)[0][0]
    native = task["id"].split("/", 1)[1]
    maximum, period = benchmark.max_steps(task["id"]), PERIODS[benchmark.backend]
    spec = {"task": task, "native_task": native, "seed": 0, "max_steps": maximum, "provider": "rosbridge"}
    outcome = {"task": native, "seed": 0, "step": maximum, "max_steps": maximum,
               "time_s": maximum * period, "success": False, "reward": 0.,
               "done": True, "reason": "max_steps"}
    initial = {"task": native, "seed": 0, "max_steps": maximum, "period_s": period,
               "metadata": {"initialization": copy.deepcopy(INITIALIZATION[benchmark.backend])}}
    record = {"valid": True, "seed": 0, "session": "native", "initialization": initial,
              "terminal": {"id": "native", "episodes": [outcome]}}
    journal = tmp_path / "episode-results.jsonl"
    journal.write_text(json.dumps(outcome) + "\n")
    return record, spec, journal


@pytest.mark.parametrize("name", FAMILIES)
@pytest.mark.parametrize("reason", ["max_steps", "timeout"])
def test_rosbridge_native_failure_is_a_valid_result(tmp_path, name, reason):
    record, spec, journal = native_record(tmp_path, name)
    record["terminal"]["episodes"][0]["reason"] = reason
    journal.write_text(json.dumps(record["terminal"]["episodes"][0]) + "\n")
    result = validate_episode(record, spec=spec, journal=journal)
    assert result["success"] is False
    assert result["steps"] == result["step_limit"] == spec["max_steps"]
    assert result["reason"] == "step_limit"


def test_rosbridge_reports_behavior_partial_credit(tmp_path):
    record, spec, journal = native_record(tmp_path, "task05")
    outcome = record["terminal"]["episodes"][0]
    outcome["q_score"] = .25
    journal.write_text(json.dumps(outcome) + "\n")
    assert validate_episode(record, spec=spec, journal=journal)["q_score"] == .25


@pytest.mark.parametrize("field,value", [("seed", 1), ("max_steps", 601),
                                         ("step", 599), ("time_s", 31.),
                                         ("task", "other"), ("reason", "reset"),
                                         ("reason", "error"), ("error", "measures failed")])
def test_rosbridge_rejects_inconsistent_native_outcomes(tmp_path, field, value):
    record, spec, journal = native_record(tmp_path)
    outcome = record["terminal"]["episodes"][0]
    outcome[field] = value
    journal.write_text(json.dumps(outcome) + "\n")
    with pytest.raises(ValueError):
        validate_episode(record, spec=spec, journal=journal)


@pytest.mark.parametrize(("name", "change"), [
    ("task02", {"init_state_index": 1}), ("task04", {"effective_layout": 8}),
    ("task03", {"requested_seed": 1}), ("task05", {"instance": None}), ("task01", {"extra": 1}),
])
def test_rosbridge_rejects_a_different_initialization(tmp_path, name, change):
    record, spec, journal = native_record(tmp_path, name)
    record["initialization"]["metadata"]["initialization"].update(change)
    with pytest.raises(ValueError, match="initialization mismatch"):
        validate_episode(record, spec=spec, journal=journal)


def test_rosbridge_records_one_episode_per_run(tmp_path):
    record, spec, journal = native_record(tmp_path)
    duplicate = copy.deepcopy(record["terminal"]["episodes"][0])
    record["terminal"]["episodes"].append(duplicate)
    journal.write_text("".join(json.dumps(v) + "\n" for v in record["terminal"]["episodes"]))
    with pytest.raises(ValueError, match="more than one episode"):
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
    for name in FAMILIES:
        family = family_loader.load(ROOT, name)
        benchmark = family.configuration()
        data = tomllib.loads((ROS / f"simulators/{benchmark.backend}/tasks.toml").read_text())
        write_json(tmp_path / "tasks.json", data["tasks"])
        selected, _ = validate_catalog(family.task_source(), benchmark, tmp_path)
        assert len(selected) == FAMILIES[name]


def test_rosbridge_coordinator_projects_public_devices_and_preserves_native_evidence(tmp_path, monkeypatch):
    from types import SimpleNamespace

    pytest.importorskip("rosbridge")
    if not (ROS / "pixi.lock").exists():
        pytest.skip("requires the rosbridge companion")
    from rosbridge.catalog import robots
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
        assert os.environ["ROS_SECURITY_ENCLAVE_OVERRIDE"] == "/owner"
        calls.append((task, kwargs["options"]))
        return managed, SimpleNamespace(wait=lambda **_: 0)

    original_setup = robots.setup

    def setup(selection, directory, **kwargs):
        assert selection == spec["task"]["id"] and kwargs["seed"] == spec["seed"]
        return original_setup(selection, directory, **kwargs)

    monkeypatch.setattr(robots, "setup", setup)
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
