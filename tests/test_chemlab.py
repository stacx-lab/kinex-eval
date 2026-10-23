"""ChemLab keeps realtime execution and native task evidence private to the owner."""

from copy import deepcopy
from pathlib import Path

import pytest
import yaml
from roboenv.provisioning.chemlab_assets import REPOSITORY, REVISION
from roboenv.tasks.catalog import load_catalog

from rlebench2.family_loader import load
from rlebench2.io import read_json, write_json
from rlebench2.task_harness import RUNTIME_SCHEMA
from rlebench2.task_harness.evidence import validate_initialization

ROOT = Path(__file__).resolve().parents[1]


def test_chemlab_native_tasks_generate_realtime_private_protocol(tmp_path, roboenv_project):
    family = load(ROOT, "task12")
    config = family.configuration()
    tasks = family.validate_tasks(roboenv_project / "catalog/tasks/isaaclab")
    assert len(tasks) == 4
    assert config.protocol.episodes == 1 and config.protocol.seeds == (0,)
    assert config.protocol.safety_timeout_sec == 28800
    assert not config.protocol.instruction_overrides
    native = load_catalog(roboenv_project / "catalog/tasks/isaaclab")
    for task, _ in tasks.values():
        assert task == native[task.id][0]
        assert config.episode(task.as_dict(), 0) == task.as_dict()
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "roboenv/deployment/1", "backend": "isaaclab",
                           "image": "sha256:" + "a" * 64, "legacy_tree_required": False,
                           "asset_directory": f"/opt/roboenv/assets/chemlab/{REVISION}",
                           "benchmark_runtime": RUNTIME_SCHEMA})
    output = tmp_path / "generated"
    generated = family.generate(config, family.task_source(), roboenv_project / "catalog",
                                deployment, output, agent_image="sha256:" + "b" * 64)
    for item in generated:
        directory = output / item["path"]
        family.validate_task(directory)
        protocol = read_json(directory / "tests/protocol.json")
        assert protocol["realtime"] and protocol["recording"]
        assert protocol["max_steps"] is None
        spec = protocol["episode_specs"][0]
        assert spec["task"]["execution_mode"] == "realtime"
        assert "max_steps" not in spec["task"]["backend_kwargs"]
        assert spec["task"]["backend_kwargs"]["asset_directory"] == f"/opt/roboenv/assets/chemlab/{REVISION}"
        owner = read_json(directory / "environment/sim/coordinator.json")
        assert owner["episodes"] == protocol["episode_specs"]
        prompt = (directory / "steps/episode_01/instruction.md").read_text()
        assert tasks[item["id"]][0].instruction in prompt
        assert 'mode is `realtime`' in prompt and 'mode is `stepped`' not in prompt
        assert 'plant.configure' not in prompt and 'task_spec' not in prompt
        assert '/opt/roboenv/assets' not in prompt
        assert not list((directory / "steps/episode_01/workdir").glob("*.yaml"))


@pytest.mark.parametrize("update", [{"max_steps": 10}, {"realtime": False}])
def test_chemlab_rejects_invalid_frame_limits(tmp_path, update):
    family = load(ROOT, "task12")
    value = family.configuration().as_dict()
    value["environment"].update(update)
    path = tmp_path / "manifest.yaml"
    path.write_text(yaml.safe_dump(value))
    with pytest.raises(ValueError):
        family.configuration(path)


def initialization():
    family = load(ROOT, "task12")
    task = next(iter(load_catalog(family.task_source()).values()))[0].as_dict()
    spec = {"task": task, "seed": 0, "max_steps": None}
    asset = task["backend_kwargs"]["task_spec"]["instruments"]["instrument"]["asset"]
    instruments = {f"unused-{i}": {} for i in range(202)}
    instruments[asset] = dict.fromkeys(("contract_sha256", "urdf_sha256", "glb_sha256"), "a" * 64)
    observation = {"schema": "roboenv/chemlab-record/1", "seed": 0,
                   "task_definition": deepcopy(task["backend_kwargs"]["task_spec"]),
                   "execution_mode": "realtime", "stop_on_success": True, "rendered": True,
                   "revision": REVISION, "budget": {"used": 17, "max": None, "unit": "action_frames"},
                   "assets": {"repository": REPOSITORY, "revision": REVISION, "instruments": instruments},
                   "sources": {"tasks/chemlab/environment.py": "b" * 64},
                   "initial_state": {"instrument": {"light.on": {"value": False}}}}
    return observation, spec


def test_chemlab_reset_identity_does_not_depend_on_live_clock():
    observation, spec = initialization()
    first = validate_initialization(observation, spec)
    observation["budget"]["used"] += 100
    assert validate_initialization(observation, spec) == first
    observation["initial_state"]["instrument"]["light.on"]["value"] = True
    assert validate_initialization(observation, spec) != first


@pytest.mark.parametrize("damage", ["seed", "task", "assets", "source", "state", "render", "mode", "budget"])
def test_chemlab_rejects_mismatched_initialization(damage):
    observation, spec = initialization()
    if damage == "seed":
        observation["seed"] = 1
    elif damage == "task":
        observation["task_definition"]["dwell_s"] = 0
    elif damage == "assets":
        observation["assets"]["revision"] = "0" * 40
    elif damage == "source":
        observation["sources"]["tasks/chemlab/environment.py"] = "missing"
    elif damage == "state":
        observation["initial_state"] = {}
    elif damage == "render":
        observation["rendered"] = False
    elif damage == "mode":
        spec["task"]["execution_mode"] = "stepped"
    elif damage == "budget":
        observation["budget"]["max"] = 3000
    with pytest.raises(ValueError):
        validate_initialization(observation, spec)
