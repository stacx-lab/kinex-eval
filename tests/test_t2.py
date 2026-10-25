"""T2 mode selection, retained initialization and portable Kinex resources."""

import copy
import json
from pathlib import Path

import pytest
import yaml

from rlebench2.family_loader import load
from rlebench2.task_harness import RUNTIME_SCHEMA
from rlebench2.task_harness.benchmark_config import Benchmark
from rlebench2.task_harness.evidence import state_hash, validate_initialization

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("config,mode,limit", [("manifest.yaml", "realtime", None),
                                             ("stepped.yaml", "stepped", 18000)])
def test_task11_explicit_modes(config, mode, limit, tmp_path, roboenv_project):
    family = load(ROOT, "task11")
    benchmark = family.configuration(ROOT / "tasks/task11" / config)
    manifest = yaml.safe_load((ROOT / "tasks/task11" / config).read_text())
    assert manifest["version"] == "0.5.0-" + mode
    assert manifest["protocol"]["seeds"] == [0, 1, 2]
    assert manifest["protocol"]["episodes"] == 3
    paths = sorted(family.task_source().glob("*/task.yaml"))
    assert len(paths) == 20
    for path in paths:
        episode = benchmark.episode(yaml.safe_load(path.read_text()), 0)
        assert episode["execution_mode"] == mode
        assert episode["backend_kwargs"]["max_steps"] == limit
        assert episode["stop_on_success"] is True
    deployment = tmp_path / "deployment.json"
    deployment.write_text(json.dumps({
        "schema": "roboenv/deployment/1", "benchmark_runtime": RUNTIME_SCHEMA,
        "backend": "isaaclab", "image": "sha256:" + "a" * 64,
        "legacy_tree_required": False,
    }))
    output = tmp_path / "generated"
    prepared = family.prepare_tasks(tmp_path / "definitions",
                                    available=roboenv_project / "catalog/tasks/isaaclab")
    generated = family.generate(benchmark, prepared["source"], roboenv_project / "catalog",
                                deployment, output, agent_image="sha256:" + "b" * 64)
    assert len(generated) == len(paths)
    definitions = {yaml.safe_load(p.read_text())["id"]: yaml.safe_load(p.read_text())
                   for p in paths}
    for entry in generated:
        directory = output / entry["path"]
        family.validate_task(directory)
        protocol = json.loads((directory / "tests/protocol.json").read_text())
        assert protocol["required_recording_views"] == ["third_person", "head", "hand"]
        episodes = sorted((directory / "environment/sim").glob("episode_*.yaml"))
        assert len(episodes) == 3
        for seed, episode_path in enumerate(episodes):
            selected = yaml.safe_load(episode_path.read_text())
            assert selected["seed"] == seed
            assert selected["execution_mode"] == mode
            assert selected["backend_kwargs"]["task_name"] == "t2-household"
            assert selected["backend_kwargs"]["max_steps"] == limit
            original = definitions[selected["id"]]
            assert selected["instruction"] == original["instruction"]
            assert selected["backend_kwargs"]["task_spec"] == original["backend_kwargs"]["task_spec"]
            assert selected["backend_kwargs"]["task_spec"]["version"] == 5
            assert list(selected["backend_kwargs"]["task_spec"]["items"]) == list(
                original["backend_kwargs"]["task_spec"]["items"])


def test_realtime_rejects_silent_frame_caps(tmp_path):
    raw = yaml.safe_load((ROOT / "tasks/task11/manifest.yaml").read_text())
    raw["environment"]["max_steps"] = 10
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError, match="wall-clock"):
        Benchmark.load(path)


def test_task11_definitions_resolve_without_provider_task_copies(roboenv_project):
    from roboenv.tasks.resolve import resolve_task
    from roboenv_runtime.adapters.isaaclab.registry import get_task

    family = load(ROOT, "task11")
    for path in sorted(family.task_source().glob("*/task.yaml")):
        resolved = resolve_task(path, project=roboenv_project)
        kwargs = resolved.task.backend_kwargs
        assert kwargs["task_name"] == "t2-household"
        factory = get_task(kwargs["task_name"])
        assert factory.definition(kwargs["task_spec"]) == kwargs["task_spec"]
        assert len(resolved.bindings.devices) == 8
        example = roboenv_project / "catalog/tasks" / resolved.task.id / "task.yaml"
        if resolved.task.id in {"isaaclab/t2-can-in-bowl", "isaaclab/t2-ordered-reach"}:
            native = yaml.safe_load(example.read_text())
            assert native["instruction"] == resolved.task.instruction
            assert native["backend_kwargs"]["task_spec"] == kwargs["task_spec"]
        else:
            assert not example.exists()


@pytest.mark.parametrize("change", ["factory", "robot", "definition"])
def test_task11_preparation_rejects_unsupported_native_inputs(tmp_path, roboenv_project, change):
    import shutil

    from rlebench2.task_harness.family_hooks import prepare_tasks

    directory = tmp_path / "task11"
    shutil.copytree(ROOT / "tasks/task11", directory)
    path = directory / "catalog/07-carry-bowl-level/task.yaml"
    task = yaml.safe_load(path.read_text())
    if change == "factory":
        task["backend_kwargs"]["task_name"] = "unknown-factory"
    elif change == "robot":
        task["robot"] = "isaaclab/unknown-robot"
    else:
        task["backend_kwargs"]["task_spec"]["stages"][0][0]["item"] = "absent"
    path.write_text(yaml.safe_dump(task))
    output = tmp_path / "prepared"
    with pytest.raises(ValueError):
        prepare_tasks(directory, output, available=roboenv_project / "catalog/tasks/isaaclab")
    assert not output.exists()


def test_t2_initialization_checks_retained_state_after_realtime_advances():
    family = load(ROOT, "task11")
    path = family.task_source() / "07-carry-bowl-level/task.yaml"
    task = family.configuration().episode(yaml.safe_load(path.read_text()), 0)
    spec = {"seed": 0, "max_steps": None, "task": task}
    initial = {"steps": 0, "fallen": False, "root": [0., 0., .8]}
    sources = {"environment.py": "a" * 64}
    definition = task["backend_kwargs"]["task_spec"]
    init = {"requested_seed": 0, "effective_seed": 0,
            "task_name": task["backend_kwargs"]["task_name"],
            "control_protocol": "booster-t2-palm-wbc/1", "control_interval_s": .02,
            "physics_interval_s": .005, "initialization_frames": 100,
            "loaded_state_sha256": state_hash(initial), "sources_sha256": state_hash(sources),
            "task_sha256": state_hash(definition), "asset_sha256": "b" * 64,
            "policy_sha256": "c" * 64}
    record = {"schema": "roboenv/booster-t2-record/1", "backend": "isaaclab",
              "task": task["id"], "seed": 0, "task_definition": definition,
              "execution_mode": "realtime", "stop_on_success": True,
              "budget": {"used": 700, "max": None, "unit": "action_frames"},
              "initial_state": initial, "initialization": init, "sources": sources}
    assert validate_initialization(record, spec) == init
    for key, value in (("execution_mode", "stepped"), ("seed", 1),
                       ("initial_state", {**initial, "root": [0, 0, .9]}), ("sources", {})):
        broken = copy.deepcopy(record)
        broken[key] = value
        with pytest.raises(ValueError, match="T2"):
            validate_initialization(broken, spec)


def test_public_resources_reach_kinex_without_owner_files(tmp_path):
    import json

    from rlebench2.agent_adapters.kinex.workspace import prepare
    from rlebench2.task_harness.coordinator import export_device_resources

    robot = tmp_path / "robot"
    device = robot / "devices/arm"
    device.mkdir(parents=True)
    for name, text in (("driver.py", "# Public driver\n"), ("model.urdf", "<robot/>"),
                       ("owner-record.json", '{"private":true}')):
        (device / name).write_text(text)
    manifest = {"schema": "roboenv/driver-resources/1", "files": ["driver.py", "model.urdf"]}
    (device / "driver-resources.json").write_text(json.dumps(manifest))
    public = tmp_path / "public"
    episode = public / "episode_01"
    descriptors = [{"name": "arm", "type": "joint", "intrinsics": {}, "extrinsics": {},
                    "actions": {}}]
    export_device_resources(robot, descriptors, episode)
    (public / "current.json").write_text(json.dumps({"directory": "episode_01"}))
    (episode / "devices.json").write_text(json.dumps(descriptors))
    (episode / "connection.json").write_text('{"endpoint":"http://sim:8123"}')
    (episode / "workspace.yaml").write_text('identity: {name: fixture}\n')
    workspace = tmp_path / "workspace"
    prepare(public, workspace)
    exported = workspace / ".kinex/devices/arm"
    assert (exported / "model.urdf").read_text() == "<robot/>"
    assert (exported / "driver.py").read_text() == "# Public driver\n"
    assert not list(public.rglob("owner-record.json"))
    assert not list(workspace.rglob("owner-record.json"))
    manifest["files"].append("owner-record.json")
    (device / "driver-resources.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="resource"):
        export_device_resources(robot, descriptors, episode)
