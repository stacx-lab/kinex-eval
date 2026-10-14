"""RoboEnv catalog selection and image deployment contracts."""

import re
from dataclasses import asdict

from .io import read_json


def catalog(source, benchmark, identifiers=None):
    if benchmark.provider == "robobridge":
        from .task_harness.bridge_catalog import catalog as bridge_catalog

        return bridge_catalog(source, benchmark, identifiers)
    from roboenv.tasks.catalog import load_catalog

    from .task_harness.instructions import validate_bindings

    inventory = load_catalog(source)
    if set(benchmark.protocol.instruction_bindings) - inventory.keys():
        raise ValueError("Unknown task in instruction_bindings")
    for task, _ in inventory.values():
        validate_bindings(task.instruction, benchmark.protocol.instruction_bindings.get(task.id, {}))
    selected = (None if benchmark.selection == "all" else benchmark.selection)
    if identifiers is not None:
        selected = identifiers
    if selected and set(selected) - inventory.keys():
        raise ValueError(f"Unknown task IDs: {sorted(set(selected) - inventory.keys())}")
    # RoboEnv loads paths in order; numbered curated directories define the order.
    return [(asdict(task), path) for key, (task, path) in inventory.items()
            if task.backend == benchmark.backend and (selected is None or key in selected)]


def deployment(path, backend, provider="roboenv"):
    """Require a self-contained simulator image, without host runtime depots."""
    data = read_json(path)
    if data.get("schema") != f"{provider}/deployment/1" or data.get("backend") != backend:
        raise ValueError("Deployment backend/schema mismatch")
    if data.get("legacy_tree_required") is not False:
        raise ValueError("Deployment must be independent of its source checkout")
    if not re.fullmatch(r"(?:sha256:|[^\s]+@sha256:)[a-f0-9]{64}", data.get("image", "")):
        raise ValueError("Deployment must reference an immutable image digest")
    if data.get("mounts") or data.get("interpreter_mode", "image") != "image":
        raise ValueError("Deployment must contain its runtime and assets in the image; rerun prepare-sim")
    environment = data.get("environment", {})
    if any(k in {"PYTHONPATH", "PYTHONHOME", "ROBOENV_TASKS", "ROBOENV_SERVER_ROBOT",
                 "ROBOENV_SERVER_MANIFEST", "ROBOENV_ENDPOINT", "ROBOENV_SOCKET",
                 "ROBOBRIDGE_ROOT", "ROBOBRIDGE_ENDPOINT", "ROBOBRIDGE_TOKEN",
                 "ROBOBRIDGE_CONNECTION_FILE"}
           for k in environment):
        raise ValueError("Deployment cannot override benchmark service configuration")
    return data
