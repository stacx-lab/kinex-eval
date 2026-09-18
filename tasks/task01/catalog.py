"""Benchmark-owned tasks; RoboEnv discovery only checks simulator availability."""

import shutil
from pathlib import Path

from roboenv.tasks.catalog import load_catalog


def task_source():
    return Path(__file__).with_name("catalog")


def validate_tasks(available):
    owned = load_catalog(task_source())
    supported = {task.backend_task for task, _ in load_catalog(available).values()}
    missing = sorted(task.backend_task for task, _ in owned.values()
                     if task.backend_task not in supported)
    if missing:
        raise ValueError(f"Prepared RoboEnv does not support curated tasks: {missing}")
    return owned


def prepare_tasks(directory, *, available):
    validate_tasks(available)
    destination = Path(directory) / "source"
    shutil.copytree(task_source(), destination / "tasks")
    return {"source": str(destination / "tasks")}
