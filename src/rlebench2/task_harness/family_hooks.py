"""Small family hooks backed by shared runtime and generation code."""

import shutil
from pathlib import Path

from roboenv.tasks.catalog import load_catalog, native_identity

from rlebench2.roboenv import catalog

from .backends import BACKENDS
from .benchmark_config import Benchmark


def configuration(directory, backend, path=None):
    benchmark = Benchmark.load(path or Path(directory) / "manifest.yaml", backend)
    available = load_catalog(Path(directory) / "catalog")
    if set(benchmark.protocol.task_step_limits) - available.keys():
        raise ValueError("Unknown task in task_step_limits")
    if set(benchmark.protocol.task_seeds) - available.keys():
        raise ValueError("Unknown task in task_seeds")
    if set(benchmark.protocol.instruction_overrides) - available.keys():
        raise ValueError("Unknown task in instruction_overrides")
    catalog(Path(directory) / "catalog", benchmark)
    return benchmark


def validate_tasks(directory, available):
    owned = load_catalog(Path(directory) / "catalog")
    benchmark = Benchmark.load(Path(directory) / "manifest.yaml")
    examples = [task for task, _ in load_catalog(available).values()]
    supported = {native_identity(task): task for task in examples}
    for task, _ in owned.values():
        backend = BACKENDS[task.backend]
        if backend.evidence == "t2":
            from roboenv_runtime.adapters.isaaclab.registry import get_task

            # The provider exposes factories and debug examples; RLE owns the layouts/goals.
            name = task.backend_kwargs.get("task_name")
            if not any(native.robot == task.robot
                       and native.backend_kwargs.get("task_name") == name for native in examples):
                raise ValueError(f"Prepared RoboEnv does not support curated tasks: {task.id}")
            factory = get_task(name)
            if factory.embodiment != "booster_t2":
                raise ValueError(f"T2 requires a Booster T2 factory: {task.id}")
            factory.definition(task.backend_kwargs.get("task_spec"))
            continue
        identity = native_identity(task)
        if identity not in supported:
            raise ValueError(f"Prepared RoboEnv does not support curated tasks: {task.id}")
        native = supported[identity]
        if (task.robot != native.robot
                or (task.id not in benchmark.protocol.instruction_overrides and task.instruction != native.instruction)
                or any(task.backend_kwargs.get(k) != native.backend_kwargs.get(k) for k in backend.metadata_keys)):
            raise ValueError(f"Curated task differs from native metadata: {task.id}")
    return owned


def prepare_tasks(directory, output, *, available):
    validate_tasks(directory, available)
    target = Path(output) / "source/tasks"
    shutil.copytree(Path(directory) / "catalog", target)
    return {"source": str(target)}
