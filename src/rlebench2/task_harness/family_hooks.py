"""Small family hooks backed by shared runtime and generation code."""

from pathlib import Path

from .benchmark_config import Benchmark
from .catalog import catalog, load_catalog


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
