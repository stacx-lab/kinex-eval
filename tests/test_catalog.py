import shutil
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from roboenv.tasks.catalog import DISCOVERERS, load_catalog, native_identity, task_name
from roboenv.tasks.model import Task

from rlebench2.cli import execute, parser
from rlebench2.family_loader import load
from rlebench2.roboenv import catalog

ROOT = Path(__file__).resolve().parents[1]
FAMILIES = {"task01": (10, 10), "task02": (40, 40), "task03": (50, 50),
            "task04": (42, 42), "task05": (10, 10), "task06": (12, 12)}
CASA = {"LoadCondimentsInFridge", "FilterMicrowavableItem", "StoreDumplings",
        "DivideBuffetTrays", "MakeCheesecakeFilling", "MultistepSteaming",
        "ScalePortioning", "ScrubCuttingBoard", "PrepareVeggieDip", "PrepareVegetableRoasting"}
TWIN = ["handover_block", "place_dual_shoes", "put_bottles_dustbin", "scan_object",
        "stack_bowls_three", "stack_blocks_three", "hanging_mug", "put_object_cabinet",
        "blocks_ranking_size", "lift_pot"]
LIBERO_SUITES = ("libero_10", "libero_spatial", "libero_object", "libero_goal")


@pytest.mark.parametrize("name", FAMILIES)
def test_formal_catalog_and_budget(name):
    family = load(ROOT, name)
    config = family.configuration()
    tasks = load_catalog(family.task_source())
    count, selected_count = FAMILIES[name]
    limits = config.protocol.task_step_limits
    assert len(tasks) == count
    assert config.version == "0.10.3-native-steps"
    assert config.protocol.episodes == 1 and config.protocol.seeds == (0,)
    assert config.protocol.safety_timeout_sec == 28800
    assert config.environment == {"realtime": False, "max_steps": max(limits.values()),
                                  "stop_on_success": True, "recording": True}
    assert set(limits) == set(tasks)
    for task, path in tasks.values():
        assert Task.from_dict(yaml.safe_load(path.read_text())) == task
        assert task.execution_mode == "stepped" and task.stop_on_success
        expected_seed = {"robotwin/scan-object-aloha-agilex": 5,
                         "robotwin/stack-bowls-three-aloha-agilex": 12,
                         "robotwin/lift-pot-aloha-agilex": 1,
                         "robotwin/beat-block-hammer-aloha-agilex": 1,
                         "robotwin/click-alarmclock-aloha-agilex": 1,
                         "robotwin/dump-bin-bigbin-aloha-agilex": 5,
                         "robotwin/pick-diverse-bottles-aloha-agilex": 1,
                         "robotwin/place-a2b-left-aloha-agilex": 16,
                         "robotwin/place-a2b-right-aloha-agilex": 8,
                         "robotwin/place-fan-aloha-agilex": 1,
                         "robotwin/place-object-scale-aloha-agilex": 2,
                         "robotwin/press-stapler-aloha-agilex": 1,
                         "robotwin/shake-bottle-aloha-agilex": 4,
                         "robotwin/shake-bottle-horizontally-aloha-agilex": 2,
                         "robotwin/stack-bowls-two-aloha-agilex": 6}.get(task.id, 0)
        assert task.seed == expected_seed
        assert task.backend_kwargs["max_steps"] == limits[task.id]
        assert "stop_on_success" not in task.backend_kwargs
        assert config.episode(task.as_dict(), 0) == task.as_dict()
    selected = [task["id"] for task, _ in catalog(family.task_source(), config)]
    assert len(selected) == selected_count
    assert config.selection == "all"
    assert selected == list(tasks)
    assert execute(parser().parse_args(["list", name]))["tasks"] == selected
    if name == "task01":
        assert set(tasks) == {"robocasa/" + task_name(v) for v in CASA}
        assert set(limits.values()) == {300 * 20}
    elif name == "task02":
        assert config.protocol.initial_state_indices == (0,)
        assert list(tasks) == [f"libero/{suite.replace('_', '-')}-{i:02d}"
                               for suite in LIBERO_SUITES for i in range(1, 11)]
        assert [(t.backend_kwargs["suite_name"], t.backend_kwargs["task_id"])
                for t, _ in tasks.values()] == [(suite, i) for suite in LIBERO_SUITES
                                              for i in range(10)]
        assert all(t.backend_kwargs["init_state_index"] == 0 for t, _ in tasks.values())
        assert set(limits.values()) == {600 + 5}
    elif name == "task04":
        assert set(limits.values()) == {75 * 25}
        assert all(not task.backend_kwargs["task_name"].endswith("_random")
                   for task, _ in tasks.values())
    elif name == "task05":
        assert config.protocol.activity_instance_ids == (0,)
        assert all(t.backend_kwargs["activity_instance_id"] == 0 for t, _ in tasks.values())
    elif name == "task03":
        names = [t.backend_kwargs["task_name"] for t, _ in tasks.values()]
        assert names[:len(TWIN)] == TWIN
        assert len(set(names)) == count
        assert names[len(TWIN):] == sorted(set(names) - set(TWIN))
        assert all(t.backend_kwargs["embodiment"] == "aloha_agilex" for t, _ in tasks.values())
        assert all(t.backend_kwargs["task_config"] == "demo_clean"
                   and t.backend_kwargs["allow_seed_substitution"] is False
                   for t, _ in tasks.values())
    elif name == "task06":
        assert set(limits.values()) == {75 * 50}
        assert all(t.robot == "simple/simple-g1" for t, _ in tasks.values())
        assert len({t.backend_kwargs["env_id"] for t, _ in tasks.values()}) == 12
        assert all(t.backend_kwargs["sim_mode"] == "mujoco_isaac"
                   and t.backend_kwargs["dr_level"] == 0
                   and t.backend_kwargs["arm_gravity_compensation"] is True for t, _ in tasks.values())


@pytest.mark.parametrize("name", FAMILIES)
def test_native_source_membership_and_reviewed_instructions(name, roboenv_project, tmp_path):
    family = load(ROOT, name)
    backend = family.configuration().backend
    if backend == "simple":
        available = roboenv_project / "catalog/tasks" / backend
        owned = family.validate_tasks(available)
        native = load_catalog(available)
        overrides = family.configuration().protocol.instruction_overrides
        assert all(task.instruction == native[key][0].instruction
                   for key, (task, _) in owned.items() if task.id not in overrides)
        assert set(owned) == set(native)
        return
    source_dir = {"libero": "LIBERO", "robotwin": "RoboTwin", "robodojo": "RoboDojo", "robocasa": "robocasa",
                  "behavior": "BEHAVIOR-1K"}[backend]
    if not any((roboenv_project / "third_party" / source_dir).iterdir()):
        pytest.skip("requires pinned native source definitions")
    examples = {native_identity(t): t for t, _ in load_catalog(roboenv_project / "catalog/tasks").values()}
    native = {}
    available = tmp_path / "available"
    for task, _ in DISCOVERERS[backend](roboenv_project, []):
        if previous := examples.get(native_identity(task)):
            task = replace(task, id=previous.id, instruction=previous.instruction)
        native[native_identity(task)] = task
        path = available / task.id / "task.yaml"
        path.parent.mkdir(parents=True)
        path.write_text(yaml.safe_dump(task.as_dict()))
    owned = family.validate_tasks(available)
    for task, _ in owned.values():
        if task.id not in family.configuration().protocol.instruction_overrides:
            assert task.instruction == native[native_identity(task)].instruction
    if backend == "robodojo":
        expected = {identity for identity, task in native.items()
                    if not task.backend_kwargs["task_name"].endswith("_random")}
        assert {native_identity(t) for t, _ in owned.values()} == expected
    if backend in {"robodojo", "robotwin"}:
        # Check the budget formula independently of manifest/catalog duplication.
        source = roboenv_project / "third_party" / source_dir
        if backend == "robotwin":
            limits = yaml.safe_load((source / "env_cfg/task_config/_eval_step_limit.yml").read_text())
        for task, _ in owned.values():
            name = task.backend_kwargs["task_name"]
            if backend == "robodojo":
                frequency = yaml.safe_load((source / "env_cfg/arx_x5.yml").read_text())["observation"]["collect_freq"]
                expected = 75 * frequency
            else:
                expected = limits[name]
            assert task.backend_kwargs["max_steps"] == expected
    if backend in {"libero", "robotwin"}:
        expected = {identity for identity, task in native.items()
                    if (task.backend_kwargs["suite_name"] in LIBERO_SUITES if backend == "libero"
                        else task.backend_kwargs["embodiment"] == "aloha_agilex")}
        assert {native_identity(t) for t, _ in owned.values()} == expected


def test_discovery_cannot_expand_curated_selection(family, tmp_path):
    available = tmp_path / "available"
    shutil.copytree(family.task_source(), available)
    value = Task.load(next(available.rglob("task.yaml"))).as_dict()
    value.update(id="robocasa/extra", backend_kwargs={"task_name": "Extra"})
    (available / "extra").mkdir()
    (available / "extra/task.yaml").write_text(yaml.safe_dump(value))
    prepared = family.prepare_tasks(tmp_path / "prepared", available=available)
    assert set(load_catalog(prepared["source"])) == set(load_catalog(family.task_source()))
    for key, (task, _) in load_catalog(prepared["source"]).items():
        assert task == load_catalog(family.task_source())[key][0]
    with pytest.raises(ValueError, match="Unknown task IDs"):
        catalog(prepared["source"], family.configuration(), ["robocasa/extra"])


@pytest.mark.parametrize("name", FAMILIES)
@pytest.mark.parametrize("change", ["missing", "instruction", "robot", "selector"])
def test_native_metadata_drift_fails_preparation(name, change, tmp_path):
    family = load(ROOT, name)
    available = tmp_path / "available"
    shutil.copytree(family.task_source(), available)
    path = next(available.rglob("task.yaml"))
    value = yaml.safe_load(path.read_text())
    if change == "missing":
        path.unlink()
    else:
        if change == "selector":
            key = {"task02": "task_id", "task05": "activity_name", "task06": "env_id"}.get(name, "task_name")
            value["backend_kwargs"][key] = 999 if key == "task_id" else "DifferentTask"
        else:
            value[change] = "other/robot" if change == "robot" else "Rewritten instruction"
        path.write_text(yaml.safe_dump(value))
    if change == "instruction" and value["id"] in family.configuration().protocol.instruction_overrides:
        assert family.validate_tasks(available)
        return
    with pytest.raises(ValueError, match="native metadata|does not support curated tasks|no task.yaml"):
        family.prepare_tasks(tmp_path / "prepared", available=available)
    assert not (tmp_path / "prepared").exists()


def test_empty_selection_requires_explicit_opt_in(tmp_path, monkeypatch):
    from rlebench2 import prepare

    family = load(ROOT, "task01")
    config = replace(family.configuration(), selection=[])
    config_path = tmp_path / "empty-selection.yaml"
    config_path.write_text(yaml.safe_dump(config.as_dict()))
    assert config.selection == []
    assert catalog(family.task_source(), config) == []
    task_id = next(iter(load_catalog(family.task_source())))
    assert [task["id"] for task, _ in catalog(family.task_source(), config, [task_id])] == [task_id]
    assert catalog(family.task_source(), replace(config, selection="all"), []) == []
    monkeypatch.setattr(prepare, "command", lambda *a, **kw: pytest.fail("No build may start"))
    with pytest.raises(ValueError, match="No tasks selected"):
        prepare.prepare(ROOT, family, tmp_path / "roboenv", tmp_path / "kinex",
                        tmp_path / "prepared", config=config_path)
    with pytest.raises(ValueError, match="No tasks matched"):
        family.generate(config, family.task_source(), tmp_path / "catalog", tmp_path / "deployment.json",
                        tmp_path / "generated", agent_image="unused")
    assert not (tmp_path / "prepared").exists()
    assert not (tmp_path / "generated").exists()
