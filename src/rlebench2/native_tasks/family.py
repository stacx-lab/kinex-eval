"""Small family hooks backed by shared runtime and generation code."""

import shutil
from pathlib import Path

from roboenv.tasks.catalog import load_catalog

from rlebench2.roboenv import catalog

from .backends import BACKENDS
from .config import Benchmark


def configuration(directory, backend, path=None):
    benchmark = Benchmark.load(path or Path(directory) / "manifest.yaml", backend)
    available = load_catalog(Path(directory) / "catalog")
    if set(benchmark.protocol.task_step_limits) - available.keys():
        raise ValueError("Unknown task in task_step_limits")
    if set(benchmark.protocol.instruction_overrides) - available.keys():
        raise ValueError("Unknown task in instruction_overrides")
    catalog(Path(directory) / "catalog", benchmark)
    return benchmark


def validate_tasks(directory, available):
    owned = load_catalog(Path(directory) / "catalog")
    supported = {task.backend_task: task for task, _ in load_catalog(available).values()}
    for task, _ in owned.values():
        if task.backend_task not in supported:
            raise ValueError(f"Prepared RoboEnv does not support curated tasks: {task.id}")
        native = supported[task.backend_task]
        backend = BACKENDS[task.backend]
        if (any(getattr(task, key) != getattr(native, key)
                for key in ("backend", "backend_task", "robot"))
                or backend.match_instruction and task.instruction != native.instruction
                or any(task.backend_kwargs.get(k) != native.backend_kwargs.get(k) for k in backend.metadata_keys)):
            raise ValueError(f"Curated task differs from native metadata: {task.id}")
    return owned


def prepare_tasks(directory, output, *, available):
    validate_tasks(directory, available)
    target = Path(output) / "source/tasks"
    shutil.copytree(Path(directory) / "catalog", target)
    return {"source": str(target)}
