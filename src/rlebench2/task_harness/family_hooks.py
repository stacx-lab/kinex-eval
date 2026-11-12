"""Small family hooks backed by shared runtime and generation code."""

from pathlib import Path

from .benchmark_config import Benchmark
from .catalog import catalog, load_catalog


def configuration(directory, backend, path=None):
    benchmark = Benchmark.load(path or Path(directory) / "manifest.yaml", backend)
    available = load_catalog(Path(directory) / "catalog")
    protocol = benchmark.protocol
    for name in ("task_step_limits", "task_seeds", "instruction_overrides"):
        if set(getattr(protocol, name)) - available.keys():
            raise ValueError(f"Unknown task in {name}")
    catalog(Path(directory) / "catalog", benchmark)
    return benchmark
