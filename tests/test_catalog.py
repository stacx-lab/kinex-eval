import shutil
from dataclasses import asdict

import pytest
import yaml
from roboenv.tasks.catalog import load_catalog
from roboenv.tasks.model import Task

from rlebench2.cli import execute, parser
from rlebench2.roboenv import catalog

EXPECTED = {"OpenFridge", "CloseCabinet", "TurnOnStove", "PickPlaceCounterToDrawer",
            "PickPlaceMicrowaveToCounter"}


def test_curated_tasks_match_public_task01_and_have_complete_configs(family):
    tasks = load_catalog(family.task_source())
    assert set(tasks) == {f"robocasa/{name}" for name in EXPECTED}
    for task, path in tasks.values():
        assert Task.from_dict(yaml.safe_load(path.read_text())) == task
        assert task.backend_task == "robocasa." + task.backend_kwargs["task_name"]
        assert task.robot == "robocasa/robocasa-panda-omron"
        assert task.backend_kwargs["realtime"] is False
        assert task.action_abstraction == "devices"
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


def test_unavailable_curated_task_fails_preparation(family, tmp_path):
    available = tmp_path / "available"
    shutil.copytree(family.task_source(), available)
    next(available.rglob("task.yaml")).unlink()
    with pytest.raises(ValueError, match="does not support curated tasks"):
        family.prepare_tasks(tmp_path / "prepared", available=available)
    assert not (tmp_path / "prepared").exists()
