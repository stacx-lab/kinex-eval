"""kinex-sim family hooks; protocol and selection live beside this module."""

import json
from pathlib import Path

import yaml

from kinex_eval.task_harness.benchmark_config import Benchmark
from kinex_eval.task_harness.generation import (
    generate,  # noqa: F401 -- family hook
    validate_task,  # noqa: F401 -- family hook
)
from kinex_eval.task_harness.images import prepare_task_image  # noqa: F401 -- family hook

DIRECTORY = Path(__file__).parent
BACKEND = "robodojo"


def configuration(path=None):
    data = yaml.safe_load(Path(path or DIRECTORY / "manifest.yaml").read_text())
    if data["protocol"].get("instruction_source", "catalog") == "catalog":
        data["protocol"]["evaluation"]["supplements"] = json.loads(
            (DIRECTORY / "openrua-instruction-supplements.json").read_text())
    return Benchmark.from_dict(data, BACKEND)


def task_source():
    return DIRECTORY / "catalog"
