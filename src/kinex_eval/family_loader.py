"""Load repository task families without adding their harnesses to sys.path."""

import importlib.util
import sys
from pathlib import Path

from .io import identity


def repository(path=None):
    candidates = [Path(path)] if path else [Path.cwd(), *Path.cwd().parents,
                                           Path(__file__).resolve().parents[2]]
    for candidate in candidates:
        if (candidate / "tasks").is_dir() and (candidate / "pyproject.toml").is_file():
            return candidate.resolve()
    raise ValueError("Run from the benchmark checkout or specify --repo")


def load(root, name):
    root = Path(root).resolve()
    directory = Path(root) / "tasks" / name
    if directory.parent != Path(root) / "tasks" or not (directory / "build.py").is_file():
        raise ValueError(f"Unknown task family: {name}")
    package = f"_kinex_eval_{identity(str(directory))}"
    if package not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            package, directory / "__init__.py", submodule_search_locations=[str(directory)]
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[package] = module
        spec.loader.exec_module(module)
    from importlib import import_module

    return import_module(package + ".build")
