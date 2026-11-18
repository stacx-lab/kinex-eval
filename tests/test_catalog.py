from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from rlebench2.cli import execute, parser
from rlebench2.family_loader import load
from rlebench2.io import write_json
from rlebench2.task_harness.catalog import FIELDS, catalog, load_catalog, load_task
from rlebench2.task_harness.ros_runtime import validate_catalog

ROOT = Path(__file__).resolve().parents[1]
TWIN = ["handover_block", "place_dual_shoes", "put_bottles_dustbin", "scan_object",
        "stack_bowls_three", "stack_blocks_three", "hanging_mug", "put_object_cabinet",
        "blocks_ranking_size", "lift_pot"]


def test_formal_catalog_and_budget():
    family = load(ROOT, "task01")
    config = family.configuration()
    tasks = load_catalog(family.task_source())
    limits = config.protocol.task_step_limits
    assert len(tasks) == 50
    assert config.version == "0.10.3-native-steps" and config.provider == "rosbridge"
    assert config.protocol.episodes == 1 and config.protocol.seeds == (0,)
    assert config.protocol.safety_timeout_sec == 28800
    assert config.environment == {"realtime": False, "max_steps": max(limits.values()),
                                  "stop_on_success": True, "recording": True}
    assert set(limits) == set(tasks)
    for task, path in tasks.values():
        assert list(task) == list(FIELDS) and task == {**yaml.safe_load(path.read_text())}
        assert task["execution_mode"] == "stepped" and task["stop_on_success"]
        assert task["backend_kwargs"]["max_steps"] == limits[task["id"]]
        assert "stop_on_success" not in task["backend_kwargs"]
        seed = config.protocol.task_seeds.get(task["id"], config.protocol.seeds)[0]
        assert task["seed"] == seed
        assert config.episode(task, 0) == task
    selected = [task["id"] for task, _ in catalog(family.task_source(), config)]
    assert config.selection == "all" and selected == list(tasks)
    assert execute(parser().parse_args(["list", "task01"]))["tasks"] == selected
    names = [t["backend_kwargs"]["task_name"] for t, _ in tasks.values()]
    assert names[:len(TWIN)] == TWIN and len(set(names)) == 50
    assert names[len(TWIN):] == sorted(set(names) - set(TWIN))
    assert all(t["backend_kwargs"]["embodiment"] == "aloha_agilex"
               and t["backend_kwargs"]["task_config"] == "demo_clean"
               and t["backend_kwargs"]["allow_seed_substitution"] is False for t, _ in tasks.values())


def test_only_rosbridge_robotwin_families_remain():
    families = execute(parser().parse_args(["list"]))["families"]
    assert families == ["task01", "task02", "task03"]
    assert {load(ROOT, name).configuration().backend for name in families} == {"robotwin", "robotwin-plus"}


@pytest.mark.parametrize("text,message", [
    ("id: robotwin/a\nrobot: robotwin/r\ninstruction: x\nextra: 1\n", "Task fields"),
    ("id: robotwin/a\nid: robotwin/b\nrobot: robotwin/r\ninstruction: x\n", "repeats a key"),
    ("id: robotwin/a\nrobot: robotwin/r\ninstruction: &i x\nbackend_kwargs: {copy: *i}\n", "aliases"),
    ("id: Robotwin/A\nrobot: robotwin/r\ninstruction: x\n", "kebab-case"),
    ("id: robotwin/a\nrobot: robotwin/r\ninstruction: x\nbackend_kwargs: {max_steps: 0}\n", "max_steps"),
    ("id: robotwin/a\nrobot: robotwin/r\ninstruction: x\nseed: -1\n", "Invalid task seed"),
])
def test_task_definitions_are_strict(tmp_path, text, message):
    path = tmp_path / "task.yaml"
    path.write_text(text)
    with pytest.raises(ValueError, match=message):
        load_task(path)


@pytest.mark.parametrize("change", ["missing", "robot", "native_task", "task_config"])
def test_prepared_inventory_drift_fails_generation(change, tmp_path):
    family = load(ROOT, "task01")
    config = family.configuration()
    entries = [{"id": task["id"], "robot": task["robot"], "native_task": task["backend_kwargs"]["task_name"],
                "task_config": task["backend_kwargs"]["task_config"]}
               for task, _ in catalog(family.task_source(), config)]
    write_json(tmp_path / "tasks.json", entries)
    validate_catalog(family.task_source(), config, tmp_path)
    if change == "missing":
        entries.pop(0)
    else:
        entries[0][change] = "other/robot" if change == "robot" else "different"
    write_json(tmp_path / "tasks.json", entries)
    with pytest.raises(ValueError, match="does not provide|mismatch"):
        validate_catalog(family.task_source(), config, tmp_path)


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
    with pytest.raises(ValueError, match="Unknown task IDs"):
        catalog(family.task_source(), config, ["robotwin/extra"])
    monkeypatch.setattr(prepare, "command", lambda *a, **kw: pytest.fail("No build may start"))
    with pytest.raises(ValueError, match="No tasks selected"):
        prepare.prepare(ROOT, family, tmp_path / "rosbridge", tmp_path / "kinex",
                        tmp_path / "prepared", config=config_path)
    with pytest.raises(ValueError, match="No tasks matched"):
        family.generate(config, family.task_source(), tmp_path / "catalog", tmp_path / "deployment.json",
                        tmp_path / "generated", agent_image="unused")
    assert not (tmp_path / "prepared").exists()
    assert not (tmp_path / "generated").exists()
