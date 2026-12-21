"""Curated task catalogs and prepared kinex-sim deployments."""

import re
from pathlib import Path

import yaml

from kinex_eval.io import read_json

from . import handson
from .instructions import validate_bindings

FIELDS = ("id", "instruction")


def load_catalog(source):
    """Numbered task directories in order, as {task ID: (task, path)}."""
    tasks = {}
    for path in sorted(Path(source).glob("*/task.yaml")):
        task = yaml.safe_load(path.read_text())
        if (not isinstance(task, dict) or set(task) != set(FIELDS)
                or any(not isinstance(task[key], str) or not task[key].strip() for key in FIELDS)):
            raise ValueError(f"Task definitions contain exactly id and instruction: {path}")
        if task["id"] in tasks:
            raise ValueError(f"Duplicate task ID: {task['id']}")
        tasks[task["id"]] = (task, path)
    return tasks


def catalog(source, benchmark, identifiers=None):
    inventory = load_catalog(source)
    if set(benchmark.protocol.instruction_bindings) - inventory.keys():
        raise ValueError("Unknown task in instruction_bindings")
    selected = identifiers if identifiers is not None else (
        None if benchmark.selection == "all" else benchmark.selection)
    # A plan binds the placeholders of the tasks it selects. Its catalog may hold another plan's definitions too,
    # as task03's holds the Hard ones, which that plan binds.
    planned = inventory if benchmark.selection == "all" else {*benchmark.selection, *(selected or ())}
    for key in planned:
        if key in inventory:
            validate_bindings(inventory[key][0]["instruction"], benchmark.protocol.instruction_bindings.get(key, {}))
    if selected and set(selected) - inventory.keys():
        raise ValueError(f"Unknown task IDs: {sorted(set(selected) - inventory.keys())}")
    if benchmark.protocol.version == handson.PROTOCOL:
        eligible = {key for key in inventory if handson.plan(benchmark.protocol, key)["trials"]}
        if selected and set(selected) - eligible:
            raise ValueError("HandsOn single_task excludes Transfer-16")
        if selected is None:
            selected = eligible
    return [(task, path) for key, (task, path) in inventory.items()
            if task["id"].split("/", 1)[0] == benchmark.backend and (selected is None or key in selected)]


def deployment(path, backend):
    """A prepared simulator deployment: its backend and the immutable image that contains its runtime."""
    data = read_json(path)
    if data.get("schema") != "kinex-sim/deployment/1" or data.get("backend") != backend:
        raise ValueError("Deployment backend/schema mismatch")
    if not re.fullmatch(r"(?:sha256:|[^\s]+@sha256:)[a-f0-9]{64}", data.get("image", "")):
        raise ValueError("Deployment image must be an immutable image ID or digest")
    return data
