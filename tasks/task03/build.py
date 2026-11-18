"""rosbridge RoboTwin family hooks; protocol and selection live beside this module."""

from pathlib import Path

from rlebench2.task_harness import family_hooks
from rlebench2.task_harness.generation import (
    generate,  # noqa: F401 -- family hook
    validate_task,  # noqa: F401 -- family hook
)
from rlebench2.task_harness.images import prepare_task_image  # noqa: F401 -- family hook

DIRECTORY = Path(__file__).parent
BACKEND = "robotwin-plus"


def configuration(path=None):
    return family_hooks.configuration(DIRECTORY, BACKEND, path)


def task_source():
    return DIRECTORY / "catalog"
