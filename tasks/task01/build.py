"""Native simulator family hooks; protocol and selection live beside this module."""

from functools import partial
from pathlib import Path

from rlebench2.native_tasks import family
from rlebench2.native_tasks.build import (
    generate,  # noqa: F401 -- family hook
    validate_task,  # noqa: F401 -- family hook
)
from rlebench2.native_tasks.images import (
    SIMULATOR_INPUTS,
    prepare_task_image,  # noqa: F401 -- family hook
)
from rlebench2.native_tasks.images import prepare_simulator as prepare_native_simulator

DIRECTORY = Path(__file__).parent
BACKEND = "robocasa"
simulator_inputs = (f"tasks/{DIRECTORY.name}/build.py", *SIMULATOR_INPUTS)


def configuration(path=None):
    return family.configuration(DIRECTORY, BACKEND, path)


def task_source():
    return DIRECTORY / "catalog"


validate_tasks = partial(family.validate_tasks, DIRECTORY)
prepare_tasks = partial(family.prepare_tasks, DIRECTORY)
prepare_simulator = partial(prepare_native_simulator, backend=BACKEND)
