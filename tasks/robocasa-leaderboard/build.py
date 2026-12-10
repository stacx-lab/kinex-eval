"""kinex-sim family hooks; protocol and selection live beside this module."""

from pathlib import Path

from kinex_eval.task_harness import family_hooks, generation
from kinex_eval.task_harness.catalog import deployment
from kinex_eval.task_harness.generation import validate_task  # noqa: F401 -- family hook
from kinex_eval.task_harness.images import prepare_task_image  # noqa: F401 -- family hook

DIRECTORY = Path(__file__).parent
BACKEND = "robocasa"
# The RoboCasa revision the leaderboard scores (1.0.1 with PrepareCoffee's corrected success check), which kinex-sim
# pins in simulators/robocasa/simulator.toml.
REVISION = "8471065f52d088a0070d310c0d6ed599d099089e"


def configuration(path=None):
    return family_hooks.configuration(DIRECTORY, BACKEND, path)


def task_source():
    return DIRECTORY / "catalog"


def generate(benchmark, source, inventory, deployment_path, out, **options):
    """The shared generation, once the prepared simulator is shown to run the pinned RoboCasa."""
    actual = deployment(deployment_path, BACKEND).get("source_identities", {}).get("manifest", {}).get(
        "source_revision")
    if actual != REVISION:
        raise ValueError(f"The prepared simulator runs RoboCasa {actual}, not the leaderboard's {REVISION}; "
                         "rerun prepare-sim with a kinex-sim that pins it")
    return generation.generate(benchmark, source, inventory, deployment_path, out, **options)
