"""LIBERO family contracts without launching native simulation or a provider."""

import copy
import json
import shutil
from importlib import import_module
from pathlib import Path

import pytest
import yaml
from roboenv.tasks.catalog import load_catalog
from roboenv.tasks.resolve import resolve_task

from rlebench2.cli import execute, parser
from rlebench2.families import load
from rlebench2.io import read_json, write_json

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def libero():
    return load(ROOT, "task02")


def test_catalog_and_protocol(libero):
    config = libero.configuration()
    tasks = load_catalog(libero.task_source())
    assert list(tasks) == [f"libero/10_{i}" for i in (5, 6, 9, 3, 0)]
    assert config.protocol.seeds == config.protocol.initial_state_indices == tuple(range(3))
    assert config.protocol.safety_timeout_sec == 28800
    assert config.environment == {"realtime": False, "max_steps": 5000, "stop_on_success": True}
    assert execute(parser().parse_args(["list", "task02"]))["tasks"] == list(tasks)
    assert "task02" in execute(parser().parse_args(["list"]))["families"]
    assert libero.required_kinex_version == "0.6.0"


@pytest.mark.parametrize("change", [
    {"initial_state_indices": [0] * 5}, {"initial_state_indices": [0, 1]},
    {"initial_state_indices": [0, 1, 2, 3, True]}, {"safety_timeout_sec": 0},
])
def test_invalid_protocol(libero, tmp_path, change):
    value = libero.configuration().as_dict()
    value["protocol"].update(change)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(value))
    with pytest.raises(ValueError):
        libero.configuration(path)


def test_generation_resolves_all_scenes_and_private_initial_states(libero, roboenv_project, tmp_path):
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "roboenv/deployment/1", "backend": "libero",
                           "image": "sha256:" + "a" * 64, "legacy_tree_required": False})
    public = tmp_path / "catalog"
    shutil.copytree(roboenv_project / "catalog/robots/libero", public / "robots/libero")
    generated = tmp_path / "generated"
    tasks = libero.generate(libero.configuration(), libero.task_source(), public, deployment,
                            generated, agent_image="sha256:" + "b" * 64)
    assert len(tasks) == 5
    for entry in tasks:
        directory = generated / entry["path"]
        loaded = libero.validate_task(directory)
        assert len(loaded.config.steps) == 3
        assert loaded.config.agent.timeout_sec == 28800
        protocol = read_json(directory / "tests/protocol.json")
        assert protocol["initial_state_indices"] == list(range(3))
        assert protocol["max_steps"] == 5000
        coordinator = read_json(directory / "environment/sim/coordinator.json")
        assert [e["initial_state_index"] for e in coordinator["episodes"]] == list(range(3))
        prompts = []
        for index in range(3):
            resolved = resolve_task(directory / f"environment/sim/episode_{index + 1:02d}.yaml",
                                    catalog=directory / "environment/sim/catalog")
            assert resolved.task.backend_kwargs["init_state_index"] == index
            assert resolved.task.seed == index
            assert resolved.task.backend_kwargs["stop_on_success"] is True
            assert resolved.task.backend_kwargs["max_steps"] == 5000
            assert {d.name for d in resolved.bindings.devices} >= {"arm", "gripper", "camera", "camera_wrist"}
            prompt = (directory / f"steps/episode_{index + 1:02d}/instruction.md").read_text()
            assert "5000 native control steps" in prompt and "28800 seconds" in prompt
            assert "Gripper stop" in prompt and "roboenv stop" in prompt
            assert not any(x in prompt for x in ("initial_state", "seed", "${", "6585", "15.28"))
            prompts.append(prompt)
        assert len(set(prompts)) == 1
        compose = yaml.safe_load((directory / "environment/docker-compose.yaml").read_text())
        assert "./sim:/opt/benchmark:ro" not in compose["services"]["main"]["volumes"]


def owner_record(tmp_path):
    init = {"suite": "libero_10", "task_id": 3, "init_state_index": 2,
            "seed": 2, "task_order_index": 0, "realtime": False, "max_steps": None,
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
    verify = import_module(libero.__package__ + ".harness.verify").validate_episode
    record, init, journal = owner_record(tmp_path)
    assert verify(record, seed=2, max_steps=None, initialization=init, journal=journal)["success"]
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
            verify(bad, seed=2, max_steps=None, initialization=init, journal=journal)
    journal.write_text(journal.read_text().splitlines()[0] + "\n")
    with pytest.raises(ValueError, match="unresolved"):
        verify(record, seed=2, max_steps=None, initialization=init, journal=journal)


def test_missing_curated_task_is_rejected(libero, tmp_path):
    shutil.copytree(libero.task_source(), tmp_path / "source")
    next((tmp_path / "source").rglob("task.yaml")).unlink()
    with pytest.raises(ValueError, match="does not support"):
        libero.prepare_tasks(tmp_path / "prepared", available=tmp_path / "source")


def test_native_scene_and_instruction_drift_is_rejected(libero, tmp_path):
    shutil.copytree(libero.task_source(), tmp_path / "source")
    path = next((tmp_path / "source").rglob("task.yaml"))
    task = yaml.safe_load(path.read_text())
    task["robot"] = "libero/libero-panda-floor"
    path.write_text(yaml.safe_dump(task))
    with pytest.raises(ValueError, match="native metadata"):
        libero.validate_tasks(tmp_path / "source")


@pytest.mark.parametrize("verified", [False, True])
def test_image_export_requires_verified_assets(libero, tmp_path, monkeypatch, verified):
    import runpy

    export = runpy.run_path(str(Path(libero.__file__).parent / "_template/simulator/export.py"))[
        "export_metadata"]
    project = tmp_path / "project"
    (project / "catalog/robots/libero/fixture").mkdir(parents=True)
    (project / "catalog/robots/libero/fixture/workspace.yaml").write_text("public facts")
    (project / "catalog/tasks").mkdir()
    (project / "catalog/tasks/private.txt").write_text("must not be copied")
    preparation = tmp_path / "preparation.json"
    write_json(preparation, {"installed": True})
    if verified:
        import hashlib

        files = {}
        for index in range(260):
            path = project / "assets" / str(index)
            path.parent.mkdir(exist_ok=True)
            path.write_text(str(index))
            files[str(path.relative_to(project))] = hashlib.sha256(path.read_bytes()).hexdigest()
        write_json(project / ".cache/roboenv/libero-assets.json", {
            "schema": "roboenv/libero-assets/1", "tasks": 130, "files": files})

    def discover(root, out, *, backends):
        assert root == project and backends == ("libero",)
        (out / "tasks").mkdir(parents=True)
        write_json(out / "inventory.json", {"source_revisions": {"LIBERO": "fixture"}})

    monkeypatch.setitem(export.__globals__, "discover", discover)
    output = tmp_path / "export"
    if not verified:
        with pytest.raises(RuntimeError, match="asset preparation"):
            export(project, output, preparation)
        assert not output.exists()
    else:
        export(project, output, preparation)
        assert (output / "catalog/robots/libero/fixture/workspace.yaml").is_file()
        assert not (output / "catalog/tasks").exists()
        assert read_json(output / "preparation.json")["environment_assets_verified"]


def test_owner_finish_uses_initialization_captured_before_stop(libero, tmp_path, monkeypatch):
    from types import SimpleNamespace

    module = import_module(libero.__package__ + ".harness.coordinator")
    evidence = tmp_path / "native/evidence"
    write_json(evidence / "terminal.json", {"status": {"terminal": True}})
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
    assert owner.finish(1) == result
