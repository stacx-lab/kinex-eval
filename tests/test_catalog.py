import shutil
from dataclasses import asdict
from pathlib import Path

import pytest
import yaml
from roboenv.tasks.catalog import load_catalog
from roboenv.tasks.model import Task

from rlebench2.cli import execute, parser
from rlebench2.families import load
from rlebench2.roboenv import catalog

EXPECTED = {"LoadCondimentsInFridge", "FilterMicrowavableItem", "StoreDumplings",
            "DivideBuffetTrays", "MakeCheesecakeFilling", "MultistepSteaming",
            "ScalePortioning", "ScrubCuttingBoard"}


def test_curated_task01_has_complete_configs(family):
    tasks = load_catalog(family.task_source())
    assert set(tasks) == {f"robocasa/{name}" for name in EXPECTED}
    for task, path in tasks.values():
        assert Task.from_dict(yaml.safe_load(path.read_text())) == task
        assert task.backend_task == "robocasa." + task.backend_kwargs["task_name"]
        assert task.robot == "robocasa/robocasa-panda-omron"
        assert task.execution_mode == "stepped"
        assert "realtime" not in task.backend_kwargs
    result = execute(parser().parse_args(["list", "task01"]))
    assert set(result["tasks"]) == set(tasks)


def test_discovery_cannot_expand_or_rewrite_curated_tasks(family, tmp_path):
    available = tmp_path / "available"
    shutil.copytree(family.task_source(), available)
    path = next(available.rglob("task.yaml"))
    value = asdict(Task.load(path))
    value["instruction"] = "Upstream changed this instruction"
    path.write_text(yaml.safe_dump(value))
    value.update(id="robocasa/Extra", backend_task="robocasa.Extra")
    (available / "extra").mkdir()
    (available / "extra/task.yaml").write_text(yaml.safe_dump(value))
    prepared = family.prepare_tasks(tmp_path / "prepared", available=available)
    assert load_catalog(prepared["source"]).keys() == load_catalog(family.task_source()).keys()
    for key, (task, _) in load_catalog(prepared["source"]).items():
        assert task == load_catalog(family.task_source())[key][0]
    with pytest.raises(ValueError, match="Unknown task IDs"):
        catalog(prepared["source"], family.configuration(), ["robocasa/Extra"])


@pytest.mark.parametrize("name", ["task01", "task02", "task03", "task04", "task05"])
def test_unavailable_curated_task_fails_preparation(name, tmp_path):
    family = load(Path(__file__).resolve().parents[1], name)
    available = tmp_path / "available"
    shutil.copytree(family.task_source(), available)
    next(available.rglob("task.yaml")).unlink()
    with pytest.raises(ValueError, match="does not support curated tasks"):
        family.prepare_tasks(tmp_path / "prepared", available=available)
    assert not (tmp_path / "prepared").exists()


def test_libero_catalog_and_protocol():
    libero = load(Path(__file__).resolve().parents[1], "task02")
    config = libero.configuration()
    tasks = load_catalog(libero.task_source())
    assert list(tasks) == ["libero/goal_3", "libero/10_9", "libero/10_3"]
    assert config.protocol.seeds == config.protocol.initial_state_indices == tuple(range(3))
    assert config.protocol.safety_timeout_sec == 28800
    assert config.environment == {"realtime": False, "max_steps": 20000, "stop_on_success": True}
    assert execute(parser().parse_args(["list", "task02"]))["tasks"] == list(tasks)
    assert "task02" in execute(parser().parse_args(["list"]))["families"]


@pytest.mark.parametrize("name,prefix,names", [
    ("task03", "robotwin/robotwin-aloha.", ["handover_block", "place_dual_shoes",
        "stack_bowls_three", "handover_mic", "put_bottles_dustbin", "scan_object"]),
    ("task04", "robodojo/", ["make_toast", "classify_objects_by_language",
        "fill_egg_holder", "store_laptop_and_headphones", "cover_blocks", "play_Xylophone",
        "store_tools_in_toolbox", "pour_by_language"]),
    ("task05", "behavior/", ["assembling_gift_baskets", "can_meat", "moving_boxes_to_storage",
        "clean_up_your_desk", "setting_the_fire", "clean_a_trumpet", "slicing_vegetables",
        "freeze_pies"]),
])
def test_curated_native_membership_and_episode_budgets(name, prefix, names):
    family = load(Path(__file__).resolve().parents[1], name)
    config = family.configuration()
    tasks = load_catalog(family.task_source())
    assert list(tasks) == [prefix + task for task in names]
    assert set(config.protocol.task_step_limits) <= tasks.keys()
    for task, _ in tasks.values():
        for index in range(config.protocol.episodes):
            episode = config.episode(asdict(task), index)
            assert episode["backend_kwargs"]["max_steps"] == task.backend_kwargs["max_steps"]
            if name == "task03":
                settling = 1
                assert episode["backend_kwargs"].get("max_settling_checks", 1) == settling


@pytest.mark.parametrize("name", ["task02", "task03", "task04"])
def test_clarified_instructions_preserve_native_identity_checks(name, tmp_path):
    from rlebench2.native_tasks.backends import BACKENDS

    family = load(Path(__file__).resolve().parents[1], name)
    available = tmp_path / "available"
    shutil.copytree(family.task_source(), available)
    path = next(available.rglob("task.yaml"))
    native = yaml.safe_load(path.read_text())
    native["instruction"] = "Original upstream instruction without completion details."
    path.write_text(yaml.safe_dump(native))
    prepared = family.prepare_tasks(tmp_path / "prepared", available=available)
    authored = load_catalog(family.task_source())[native["id"]][0]
    assert load_catalog(prepared["source"])[native["id"]][0] == authored

    key = BACKENDS[authored.backend].metadata_keys[0]
    original = native["backend_kwargs"][key]
    native["backend_kwargs"][key] = "different-native-task"
    path.write_text(yaml.safe_dump(native))
    with pytest.raises(ValueError, match="differs from native metadata"):
        family.prepare_tasks(tmp_path / "wrong-task", available=available)
    native["backend_kwargs"][key] = original
    native["robot"] = "other/robot"
    path.write_text(yaml.safe_dump(native))
    with pytest.raises(ValueError, match="differs from native metadata"):
        family.prepare_tasks(tmp_path / "wrong-robot", available=available)
