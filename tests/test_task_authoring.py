"""The repository skill creates families without launching an evaluation."""

import importlib.util
import shutil
from pathlib import Path

import pytest

from rlebench2.families import load

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".agents/skills/add-rlebench-task/scripts/add_task.py"
spec = importlib.util.spec_from_file_location("task_authoring", SCRIPT)
authoring = importlib.util.module_from_spec(spec)
spec.loader.exec_module(authoring)


@pytest.mark.parametrize("backend,recipe,ids", [
    ("libero", "task02", ["libero/10_3", "libero/10_5"]),
    ("robocasa", "task01", ["robocasa/OpenFridge", "robocasa/TurnOnStove"]),
])
def test_create_load_generate_and_refuse_replacement(tmp_path, backend, recipe, ids, roboenv_project):
    from rlebench2.io import write_json

    root = tmp_path / "bench"
    shutil.copytree(ROOT / "tasks" / recipe, root / "tasks" / recipe,
                    ignore=shutil.ignore_patterns("__pycache__", "dev", "0[1-9]-*"))
    # Copy the authored catalog explicitly because generated and catalog entries share slug syntax.
    shutil.copytree(ROOT / "tasks" / recipe / "catalog", root / "tasks" / recipe / "catalog",
                    dirs_exist_ok=True)
    (root / "pyproject.toml").write_text("# fixture\n")
    source = ROOT / "tasks" / recipe / "catalog"
    result = authoring.create(root, "task03", backend, ids, source=source)
    assert result["evaluation_launched"] is False
    family = load(root, "task03")
    assert family.configuration().name == "task03"
    assert not (root / "tasks/task03/selection.json").exists()
    assert not (root / "tasks/task03/dev").exists()
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "roboenv/deployment/1", "backend": backend,
                           "image": "sha256:" + "a" * 64, "legacy_tree_required": False})
    generated = family.generate(family.configuration(), family.task_source(),
                                roboenv_project / "catalog", deployment, tmp_path / "generated",
                                agent_image="sha256:" + "b" * 64)
    assert [t["id"] for t in generated] == ids
    assert len(family.validate_task(tmp_path / "generated" / generated[0]["path"]).config.steps) == (3 if backend == "libero" else 5)
    with pytest.raises(ValueError, match="existing family"):
        authoring.create(root, "task03", backend, ids, source=source)
    with pytest.raises(ValueError, match="Unknown native"):
        authoring.create(root, "task04", backend, ["missing"], source=source)
    assert not (root / "tasks/task04").exists()
    assert not list((root / "tasks").glob(".add-task-*"))
