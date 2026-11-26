"""Publish Harbor tasks under generated/, tracking only owned generated entries."""

import re
import shutil
import tomllib
from pathlib import Path

from .artifacts import MARKER, output_path, owner, registry, track_output
from .io import read_json, write_json


def discover(root):
    """Read task IDs from the generated Harbor directories themselves."""
    tasks = []
    root = Path(root)
    paths = [root / "task.toml"] if (root / "task.toml").is_file() else sorted(root.glob("*/task.toml"))
    for path in paths:
        config = tomllib.loads(path.read_text())
        tasks.append({"id": config.get("metadata", {}).get("task_id", path.parent.name),
                      **({"base_id": config["metadata"]["base_task_id"]}
                         if "base_task_id" in config.get("metadata", {}) else {}),
                      "path": str(path.parent.relative_to(root))})
    if not tasks:
        raise ValueError(f"No Harbor tasks found in {root}; run kinex-eval prepare or generate first")
    if len({task["id"] for task in tasks}) != len(tasks):
        raise ValueError("Task directories have duplicate task IDs")
    return tasks


def publish(root, family, staged):
    """Publish only complete task directories; never adopt the authored family directory."""
    root, staged = Path(root).resolve(), Path(staged)
    target = root / "generated" / family
    names = sorted(path.name for path in staged.iterdir() if path.is_dir())
    if not names:
        raise ValueError("No generated task directories")
    record_path = registry(root, family)
    ownership = owner(root, family)
    record = read_json(record_path) if record_path.exists() else {**ownership, "outputs": []}
    if any(record.get(key) != value for key, value in ownership.items()):
        raise ValueError("Artifact registry ownership mismatch")
    previous = record.get("task_paths", [])
    for name in {*names, *previous}:
        if not re.fullmatch(r"[0-9]{2}-[a-z0-9]+(?:-[a-z0-9]+)*", name):
            raise ValueError("Generated tasks must use numbered directory names")
        path = output_path(root, target / name)
        if path.exists():
            marker = path / MARKER
            if not marker.is_file() or marker.is_symlink() or read_json(marker) != ownership:
                raise ValueError(f"Refusing to replace an unowned task directory: {path}")
    for name in names:
        if not (staged / name / "task.toml").is_file():
            raise ValueError(f"Incomplete generated task: {name}")
    # Checks finish before replacing any current task or authored file.
    for name in names:
        track_output(root, family, target / name, create=False)
    target.mkdir(parents=True, exist_ok=True)
    for name in {*previous, *names}:
        destination = target / name
        if destination.exists():
            shutil.rmtree(destination)
        if name in names:
            (staged / name).rename(destination)
            write_json(destination / MARKER, ownership)
    record = read_json(record_path)
    record["task_paths"] = names
    write_json(record_path, record)
    return {"taskset": str(target)}
