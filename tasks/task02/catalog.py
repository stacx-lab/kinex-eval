"""Benchmark-owned tasks; RoboEnv discovery only checks simulator availability."""

import shutil
from pathlib import Path

from roboenv.tasks.catalog import load_catalog


def task_source():
    return Path(__file__).with_name("catalog")


def validate_tasks(available):
    owned = load_catalog(task_source())
    supported = {task.backend_task: task for task, _ in load_catalog(available).values()}
    missing = sorted(task.backend_task for task, _ in owned.values()
                     if task.backend_task not in supported)
    if missing:
        raise ValueError(f"Prepared RoboEnv does not support curated tasks: {missing}")
    for task, _ in owned.values():
        native = supported[task.backend_task]
        if (task.backend != native.backend or task.robot != native.robot
                or task.instruction != native.instruction
                or any(task.backend_kwargs.get(key) != native.backend_kwargs.get(key)
                       for key in ("suite_name", "task_id"))):
            raise ValueError(f"Curated task differs from native metadata: {task.id}")
    return owned


def prepare_tasks(directory, *, available):
    validate_tasks(available)
    destination = Path(directory) / "source"
    shutil.copytree(task_source(), destination / "tasks")
    return {"source": str(destination / "tasks")}
