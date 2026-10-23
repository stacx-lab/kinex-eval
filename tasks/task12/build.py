"""Native simulator family hooks; protocol and selection live beside this module."""

from functools import partial
from pathlib import Path

from rlebench2.task_harness import family_hooks
from rlebench2.task_harness.generation import (
    generate,  # noqa: F401 -- family hook
    validate_task,  # noqa: F401 -- family hook
)
from rlebench2.task_harness.images import (
    SIMULATOR_INPUTS,
    prepare_task_image,  # noqa: F401 -- family hook
)
from rlebench2.task_harness.images import prepare_simulator as prepare_native_simulator

DIRECTORY = Path(__file__).parent
BACKEND = "isaaclab"
simulator_namespace = "isaaclab-chemlab"
simulator_inputs = (f"tasks/{DIRECTORY.name}/build.py", *SIMULATOR_INPUTS)


def configuration(path=None):
    return family_hooks.configuration(DIRECTORY, BACKEND, path)


def task_source():
    return DIRECTORY / "catalog"


validate_tasks = partial(family_hooks.validate_tasks, DIRECTORY)
prepare_tasks = partial(family_hooks.prepare_tasks, DIRECTORY)
prepare_simulator = partial(prepare_native_simulator, backend=BACKEND, asset_family="chemlab")
