"""kinex-sim family hooks; protocol and selection live beside this module."""

from pathlib import Path

from kinex_eval.task_harness import family_hooks, generation
from kinex_eval.task_harness.generation import validate_task  # noqa: F401 -- family hook
from kinex_eval.task_harness.images import prepare_task_image  # noqa: F401 -- family hook

DIRECTORY = Path(__file__).parent
BACKEND = "robocasa"
# The RoboCasa the RoboCasa365 leaderboard scores with: 1.0.1 with PrepareCoffee's corrected success check.
REVISION = "8471065f52d088a0070d310c0d6ed599d099089e"


def configuration(path=None):
    return family_hooks.configuration(DIRECTORY, BACKEND, path)


def task_source():
    return DIRECTORY / "catalog"


def generate(benchmark, source, inventory, deployment_path, out, **options):
    return generation.generate(benchmark, source, inventory, deployment_path, out, native_revision=REVISION,
                               **options)
