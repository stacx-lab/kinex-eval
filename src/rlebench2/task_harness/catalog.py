"""Curated task catalogs and prepared rosbridge deployments."""

import json
import re
from pathlib import Path

import yaml

from rlebench2.io import read_json

from .instructions import validate_bindings

# Field order and defaults of the curated task format; generated episode files keep this order.
DEFAULTS = {"backend_kwargs": {}, "seed": 0, "budget_mode": "official",
            "execution_mode": "realtime", "stop_on_success": False}
FIELDS = ("id", "robot", "instruction", *DEFAULTS)


class _Loader(yaml.SafeLoader):
    """Finite JSON-compatible documents: no aliases and no duplicate keys."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError("Task YAML aliases are not supported")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(key, deep=deep) for key, _ in node.value]
        if len(keys) != len(set(keys)):
            raise ValueError("Task YAML repeats a key")
        return super().construct_mapping(node, deep=deep)


def load_task(path):
    """Validate one curated task definition and return it with its defaults, in field order."""
    value = yaml.load(Path(path).read_text(), Loader=_Loader)
    if not isinstance(value, dict) or set(value) - set(FIELDS) or {"id", "robot", "instruction"} - set(value):
        raise ValueError(f"Task fields are {', '.join(FIELDS)}: {path}")
    task = {key: value.get(key, DEFAULTS.get(key)) for key in FIELDS}
    try:
        json.dumps(task, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Task values must be JSON-compatible: {path}") from exc
    kwargs = task["backend_kwargs"]
    if not isinstance(task["id"], str) or not re.fullmatch(
            r"[a-z0-9]+(?:-[a-z0-9]+)*/[a-z0-9]+(?:-[a-z0-9]+)*", task["id"]):
        raise ValueError(f"Task IDs use simulator/lowercase-kebab-case: {path}")
    if not isinstance(task["robot"], str) or any(
            not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", part) for part in task["robot"].split("/")):
        raise ValueError(f"Invalid task robot: {path}")
    if not isinstance(task["instruction"], str) or not task["instruction"].strip():
        raise ValueError(f"Task instruction must be nonempty text: {path}")
    if not isinstance(kwargs, dict) or "realtime" in kwargs:
        raise ValueError(f"backend_kwargs must be a mapping without realtime: {path}")
    maximum = kwargs.get("max_steps")
    if maximum is not None and (type(maximum) is not int or maximum <= 0):
        raise ValueError(f"max_steps must be a positive integer or null: {path}")
    if (type(task["seed"]) is not int or task["seed"] < 0
            or task["execution_mode"] not in ("stepped", "realtime")
            or task["budget_mode"] not in ("official", "practice")
            or type(task["stop_on_success"]) is not bool):
        raise ValueError(f"Invalid task seed, execution mode, budget mode or success policy: {path}")
    return task


def load_catalog(source):
    """Task definitions under source in path order, as {task ID: (task, path)}."""
    tasks = {}
    for path in sorted(Path(source).rglob("task.yaml")):
        task = load_task(path)
        if task["id"] in tasks:
            raise ValueError(f"Duplicate task ID: {task['id']}")
        tasks[task["id"]] = (task, path)
    if not tasks:
        raise ValueError(f"No task.yaml definitions in {source}")
    return tasks


def catalog(source, benchmark, identifiers=None):
    """The benchmark's selected tasks with their effective instructions, in catalog order."""
    inventory = load_catalog(source)
    templates = benchmark.protocol.instruction_templates
    if set(templates) - inventory.keys():
        raise ValueError("Unknown task in instruction_templates")
    native = benchmark.protocol.instruction_source == "native"
    inventory = {key: ({**task, "instruction": "{instruction}" if native
                        else templates.get(key, task["instruction"])}, path)
                 for key, (task, path) in inventory.items()}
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
    """Require a self-contained rosbridge simulator image, without host runtime depots."""
    data = read_json(path)
    if data.get("schema") != "rosbridge/deployment/1" or data.get("backend") != backend:
        raise ValueError("Deployment backend/schema mismatch")
    if data.get("legacy_tree_required") is not False:
        raise ValueError("Deployment must be independent of its source checkout")
    if not re.fullmatch(r"(?:sha256:|[^\s]+@sha256:)[a-f0-9]{64}", data.get("image", "")):
        raise ValueError("Deployment must reference an immutable image digest")
    if data.get("mounts") or data.get("interpreter_mode", "image") != "image":
        raise ValueError("Deployment must contain its runtime and assets in the image; rerun prepare-sim")
    if {"PYTHONPATH", "PYTHONHOME"} & set(data.get("environment", {})):
        raise ValueError("Deployment cannot override benchmark service configuration")
    return data
