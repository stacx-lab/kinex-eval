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
from rlebench2.io import read_json, write_json
from rlebench2.task_harness import RUNTIME_SCHEMA
from rlebench2.task_harness.catalog import catalog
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
    family = family_loader.load(ROOT, "task01")
    original = family.configuration()
    benchmark = replace(original, extension=extension)
    assert benchmark.protocol == original.protocol and benchmark.environment == original.environment
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "rosbridge/deployment/1", "backend": "robotwin",
                           "image": "sha256:" + "1" * 64, "legacy_tree_required": False,
                           "mounts": [], "benchmark_runtime": RUNTIME_SCHEMA})
    output = tmp_path / "tasks"
    generate(benchmark, family.task_source(), tmp_path, deployment, output,
             identifiers=["robotwin/handover-block-aloha-agilex"], agent_image="sha256:" + "2" * 64)
    protocol = json.loads((next(output.iterdir()) / "tests/protocol.json").read_text())
    assert protocol["extension"] == extension
    assert protocol["episode_specs"][0]["max_steps"] == 800
    assert protocol["episode_specs"][0]["seed"] == 0
    assert seen == [800]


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
    family = family_loader.load(ROOT, "task01")
    benchmark = replace(family.configuration(), extension=extension)
    receipt = tmp_path / "prepared.json"
    write_json(receipt, {"provider": "rosbridge", "benchmark_config": benchmark.as_dict()})
    seen = []
    def generate(root, family, prepared, current, **kwargs):
        seen.append(current)
        return {"taskset": str(tmp_path / "tasks")}
    monkeypatch.setattr(prepare, "generate_tasks", generate)
    monkeypatch.setattr(artifacts, "operation_lock", lambda root: nullcontext())
    monkeypatch.setattr(tasksets, "discover", lambda path: [])
    args = cli.parser().parse_args(["--repo", str(ROOT), "generate", "task01", "--prepared", str(receipt)])
    cli.execute(args)
    assert seen[0].extension == extension and seen[0].protocol == benchmark.protocol
    assert json.loads(receipt.read_text())["benchmark_config"] == benchmark.as_dict()
    args.config = ROOT / "tasks/task01/manifest.yaml"
    with pytest.raises(ValueError, match="extension changed"):
        cli.execute(args)
    assert len(seen) == 1


@pytest.mark.parametrize(("name", "count"), [("task01", 50), ("task02", 50), ("task03", 400)])
def test_rosbridge_generates_curated_families_without_changing_protocol(tmp_path, name, count):
    family = family_loader.load(ROOT, name)
    original = benchmark = family.configuration()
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
        assert options["max_steps"] == spec["max_steps"] and options["randomize"] is True
        assert options["record_final_frame"] is True
        assert options["record_sync"] is True
        assert options["report_end_reason"] is False
        assert options["early_stop"] is True and "stop_on_success" not in options
        from rosbridge.runs.api import recording_settings

        assert recording_settings(options)[1:3] == (960, 720)
        compose = yaml.safe_load((directory / "environment/docker-compose.yaml").read_text())
        env = compose["services"]["main"]["environment"]
        assert env["ROS_SECURITY_STRATEGY"] == "Enforce"
        assert env["RMW_IMPLEMENTATION"] == "rmw_cyclonedds_cpp"
        assert "ROBOENV_ENDPOINT" not in env
        prompt = adapt_instruction((directory / "steps/episode_01/instruction.md").read_text())
        assert "roboenv stop" not in prompt and "roboenv describe" not in prompt
        assert "JointTrajectory" in prompt and "`.kinex/tools/`" in prompt
        assert tomllib.loads((directory / "task.toml").read_text())["metadata"]["provider"] == "rosbridge"


@pytest.mark.parametrize("change", [{"provider": "roboenv"}, {"provider": "robobridge"},
                                    {"backend": "libero"}, {"environment": {"realtime": True}}])
def test_benchmarks_require_stepped_rosbridge_robotwin(change):
    from rlebench2.task_harness.benchmark_config import Benchmark

    value = family_loader.load(ROOT, "task01").configuration().as_dict()
    for key, item in change.items():
        value[key] = {**value[key], **item} if isinstance(item, dict) else item
    with pytest.raises(ValueError, match="provider|backend|stepped"):
        Benchmark.from_dict(value)


def native_record(tmp_path):
    family = family_loader.load(ROOT, "task01")
    benchmark = family.configuration()
    task = catalog(family.task_source(), benchmark)[0][0]
    spec = {"task": benchmark.episode(task, 0), "seed": 0, "max_steps": 800, "provider": "rosbridge"}
    outcome = {"episode": 0, "task": "handover_block", "seed": 0, "step": 800,
               "max_steps": 800, "time_s": 32., "success": False, "reward": 0.,
               "done": True, "reason": "timeout"}
    initial = {"episode": 0, "task": "handover_block", "seed": 0, "max_steps": 800,
               "period_s": .04, "metadata": {"task_config": "demo_clean",
                                             "initialization": {"requested_seed": 0}}}
    record = {"valid": True, "seed": 0, "session": "native", "initialization": initial,
              "terminal": {"id": "native", "episodes": [outcome]}}
    journal = tmp_path / "episode-results.jsonl"
    journal.write_text(json.dumps(outcome) + "\n")
    return record, spec, journal


def test_rosbridge_native_failure_is_valid_at_the_step_limit(tmp_path):
    record, spec, journal = native_record(tmp_path)
    result = validate_episode(record, spec=spec, journal=journal)
    assert result["success"] is False
    assert result["steps"] == result["step_limit"] == 800
    assert result["reason"] == "step_limit"


@pytest.mark.parametrize("field,value", [("seed", 1), ("max_steps", 801),
                                         ("step", 799), ("time_s", 33.),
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
    record["terminal"]["episodes"][0]["time_s"] = 80.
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
    for name in ("task01", "task02", "task03"):
        family = family_loader.load(ROOT, name)
        benchmark = family.configuration()
        data = tomllib.loads((ROS / f"simulators/{benchmark.backend}/tasks.toml").read_text())
        write_json(tmp_path / "tasks.json", data["tasks"])
        validate_catalog(family.task_source(), benchmark, tmp_path)


def test_plus_revised_instructions_cover_all_configurations_and_bind_current_scene(tmp_path):
    from rlebench2.task_harness.instructions import resolve_instruction

    family = family_loader.load(ROOT, "task03")
    native = family.configuration()
    revised = family.configuration(ROOT / "tasks/task03/manifest-rle.yaml")
    assert revised.name != native.name and revised.version != native.version
    assert revised.environment == native.environment
    for key in ("episodes", "seeds", "task_seeds", "task_step_limits", "safety_timeout_sec"):
        assert getattr(revised.protocol, key) == getattr(native.protocol, key)
    hard = family_loader.load(ROOT, "task02")
    goals = {task["backend_kwargs"]["task_name"]: task["instruction"]
             for task, _ in catalog(hard.task_source(), hard.configuration())}
    entries = catalog(family.task_source(), revised)
    assert len(entries) == len(revised.protocol.instruction_overrides) == 400
    assert all(task["instruction"] == "{instruction}" for task, _ in catalog(family.task_source(), native))
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "rosbridge/deployment/1", "backend": "robotwin-plus",
                           "image": "sha256:" + "1" * 64, "legacy_tree_required": False,
                           "mounts": [], "benchmark_runtime": RUNTIME_SCHEMA})
    output = tmp_path / "generated"
    generate(revised, family.task_source(), tmp_path / "catalog", deployment,
             output, agent_image="sha256:" + "2" * 64)
    for task, path in entries:
        assert task["instruction"] == goals[task["backend_kwargs"]["task_name"]]
        spec = read_json(output / path.parent.name / "tests/protocol.json")["episode_specs"][0]
        assert spec["instruction_template"]["policy"] == "modified"
        for side, appearance in (("left", "red bottle"), ("right", "blue bottle")):
            context = {"instruction": "Unused native wording", "target_side": side,
                       "bottle": {"description": appearance}, "object": {"description": appearance},
                       "scanner": {"description": "black scanner"},
                       "objects": {"A": {"description": appearance}, "B": {"description": "white cup"}}}
            resolved = resolve_instruction(spec, {"task": {"id": task["id"], "context": context}})
            assert "Unused native wording" not in resolved["prompt"]
            assert "{" not in resolved["instruction"] and "}" not in resolved["instruction"]
            if task["backend_kwargs"]["task_name"] == "adjust_bottle":
                assert side in resolved["instruction"] and appearance in resolved["instruction"]


@pytest.mark.parametrize("task_config", ["demo_randomized", "demo_language_plus"])
def test_rosbridge_rejects_native_evidence_from_wrong_robotwin_configuration(tmp_path, task_config):
    record, spec, journal = native_record(tmp_path)
    backend = "robotwin-plus" if task_config == "demo_language_plus" else "robotwin"
    spec.update(max_steps=400, task={"id": backend + "/test", "backend_kwargs": {
        "task_name": "test", "task_config": task_config}})
    initial = record["initialization"]
    initial.update(task="test", max_steps=400, period_s=.04,
                   metadata={"task_config": task_config, "initialization": {"requested_seed": 0}})
    outcome = record["terminal"]["episodes"][0]
    outcome.update(task="test", max_steps=400, step=400, time_s=16.)
    journal.write_text(json.dumps(outcome) + "\n")
    assert validate_episode(record, spec=spec, journal=journal)["success"] is False
    initial["metadata"]["task_config"] = "demo_clean"
    with pytest.raises(ValueError, match="configuration"):
        validate_episode(record, spec=spec, journal=journal)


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
    assert result["valid"] and calls[0][1]["max_steps"] == 800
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
