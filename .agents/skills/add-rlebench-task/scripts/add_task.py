#!/usr/bin/env python3
"""Create an authored family from a supported simulator recipe; never launch evaluation."""

import argparse
import json
import re
import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path

import yaml
from roboenv.tasks.catalog import discover, load_catalog

from rlebench2.families import load, repository

# Recipes own backend-specific installation, initialization and verifier semantics.
RECIPES = {"robocasa": "task01", "libero": "task02"}
INPUTS = ("__init__.py", "build.py", "config.py", "catalog.py", "image.py", "simulator.py",
          "assets.py", "harness", "_template")


def create(root, family, simulator, subtasks, *, source=None, project=None, config=None):
    root = repository(root)
    if not re.fullmatch(r"task[0-9]{2}", family):
        raise ValueError("Use a family name such as task03")
    if simulator not in RECIPES:
        raise ValueError("No verified recipe for this simulator; implement its family hooks first")
    destination = root / "tasks" / family
    if destination.exists() or destination.is_symlink():
        raise ValueError(f"Refusing to replace an existing family: {family}")
    if not subtasks or len(set(subtasks)) != len(subtasks):
        raise ValueError("Provide unique native task IDs in the desired subtask order")
    recipe = load(root, RECIPES[simulator])
    benchmark = recipe.configuration(config)
    if benchmark.backend != simulator:
        raise ValueError("Protocol backend differs from selected simulator")
    with tempfile.TemporaryDirectory(prefix=".add-task-", dir=root / "tasks") as temporary:
        temporary = Path(temporary)
        if source is None:
            if project is None:
                raise ValueError("Provide --source TASK_CATALOG or --roboenv PREPARED_PROJECT")
            # Metadata discovery only: missing pinned assets fail without downloading them.
            discover(Path(project).resolve(), temporary / "discovered", backends=(simulator,))
            source = temporary / "discovered/tasks"
        available = load_catalog(source)
        if set(subtasks) - available.keys():
            raise ValueError(f"Unknown native task IDs: {sorted(set(subtasks) - available.keys())}")
        selected = [available[key][0] for key in subtasks]
        if any(t.backend != simulator or t.action_abstraction != "devices" for t in selected):
            raise ValueError("Subtasks must use the selected simulator's device interface")
        staged = temporary / family
        staged.mkdir()
        recipe_dir = Path(recipe.__file__).parent
        for name in INPUTS:
            origin, target = recipe_dir / name, staged / name
            if origin.is_dir():
                shutil.copytree(origin, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            elif origin.is_file():
                shutil.copy2(origin, target)
        manifest = benchmark.as_dict()
        manifest.update(name=family, version="0.1.0", selection="all")
        (staged / "manifest.yaml").write_text(yaml.safe_dump(manifest, sort_keys=False))
        for index, task in enumerate(selected, 1):
            slug = re.sub(r"[^a-z0-9]+", "-", task.id.lower()).strip("-")
            directory = staged / "catalog" / f"{index:02d}-{slug}"
            directory.mkdir(parents=True)
            value = asdict(task)
            value["backend_kwargs"].update(benchmark.environment)
            (directory / "task.yaml").write_text(yaml.safe_dump(value, sort_keys=False))
        # Validate the manifest and catalog before publishing the authored directory.
        recipe.configuration(staged / "manifest.yaml")
        load_catalog(staged / "catalog")
        (staged / "README.md").write_text(
            f"# {family}: {simulator}\n\n"
            f"Curated native tasks: {', '.join(subtasks)}.\n\n"
            f"Protocol recipe: `{RECIPES[simulator]}`; inspect `manifest.yaml` before freezing a run. "
            "This scaffold contains no evaluation results or historical controllers.\n\n"
            f"List: `rlebench list {family}`. Prepare the simulator explicitly with "
            f"`rlebench prepare-sim {family}`, then `rlebench prepare {family}`. "
            "Neither command runs an evaluation. See `docs/task-authoring.md` for validation.\n"
        )
        (staged / "authoring.json").write_text(json.dumps({
            "schema": "rlebench/task-authoring/1", "simulator": simulator,
            "recipe": RECIPES[simulator], "subtasks": subtasks,
            "evaluation_launched": False,
        }, indent=2) + "\n")
        staged.rename(destination)
    return {"family": family, "simulator": simulator, "subtasks": subtasks,
            "path": str(destination), "evaluation_launched": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("family")
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--simulator", required=True, choices=sorted(RECIPES))
    parser.add_argument("--subtasks", nargs="+", required=True)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--source", type=Path, help="Prepared/discovered RoboEnv task catalog")
    inputs.add_argument("--roboenv", type=Path, help="Prepared project with pinned native assets")
    parser.add_argument("--config", type=Path, help="Explicit protocol override; defaults to backend recipe")
    args = parser.parse_args()
    try:
        result = create(args.repo, args.family, args.simulator, args.subtasks,
                        source=args.source, project=args.roboenv, config=args.config)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"add_task: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
