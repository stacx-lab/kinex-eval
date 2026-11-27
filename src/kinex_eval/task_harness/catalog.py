"""Curated task catalogs and prepared kinex-sim deployments."""

import re
from pathlib import Path

import yaml

from kinex_eval.io import read_json

from .instructions import validate_bindings

FIELDS = ("id", "robot", "instruction")


def load_catalog(source):
    """Numbered task directories in order, as {task ID: (task, path)}."""
    tasks = {}
    for path in sorted(Path(source).glob("*/task.yaml")):
        task = yaml.safe_load(path.read_text())
        if (not isinstance(task, dict) or set(task) != set(FIELDS)
                or any(not isinstance(task[key], str) or not task[key].strip() for key in FIELDS)):
            raise ValueError(f"Task definitions contain exactly id, robot and instruction: {path}")
        if task["id"] in tasks:
            raise ValueError(f"Duplicate task ID: {task['id']}")
        tasks[task["id"]] = (task, path)
    return tasks


def catalog(source, benchmark, identifiers=None):
    inventory = load_catalog(source)
    if set(benchmark.protocol.instruction_bindings) - inventory.keys():
        raise ValueError("Unknown task in instruction_bindings")
    for task, _ in inventory.values():
        validate_bindings(task["instruction"], benchmark.protocol.instruction_bindings.get(task["id"], {}))
    selected = identifiers if identifiers is not None else (
        None if benchmark.selection == "all" else benchmark.selection)
    if selected and set(selected) - inventory.keys():
        raise ValueError(f"Unknown task IDs: {sorted(set(selected) - inventory.keys())}")
    return [(task, path) for key, (task, path) in inventory.items()
            if task["id"].split("/", 1)[0] == benchmark.backend and (selected is None or key in selected)]


def deployment(path, backend):
    """Require a self-contained simulator image, without host runtime depots."""
    data = read_json(path)
    if data.get("schema") != "kinex-sim/deployment/1" or data.get("backend") != backend:
        raise ValueError("Deployment backend/schema mismatch")
    if data.get("legacy_tree_required") is not False or data.get("mounts"):
        raise ValueError("Deployment must be independent of its source checkout")
    if not re.fullmatch(r"(?:sha256:|[^\s]+@sha256:)[a-f0-9]{64}", data.get("image", "")):
        raise ValueError("Deployment image must be an immutable image ID or digest")
    return data
