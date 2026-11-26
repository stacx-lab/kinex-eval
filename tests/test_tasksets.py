"""Generated task publication and cleanup must preserve separate authored sources."""

from pathlib import Path

import pytest

from kinex_eval import artifacts
from kinex_eval.tasksets import discover, publish


def staged(root, names):
    root.mkdir()
    for name in names:
        (root / name).mkdir()
        (root / name / "task.toml").write_text('schema_version = "1.4"\n')
    return root


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "repo"
    family = root / "tasks/task01"
    (family / "catalog/01-authored").mkdir(parents=True)
    (family / "catalog/01-authored/task.yaml").write_text("authored definition")
    (family / "build.py").write_text("authored generator")
    (family / "manifest.yaml").write_text("authored protocol")
    return root, family


def test_publish_replaces_only_managed_tasks_and_clean_preserves_sources(
    repository, tmp_path, monkeypatch,
):
    root, family = repository
    generated = root / "generated/task01"
    publish(root, "task01", staged(tmp_path / "first", ["01-first", "02-second"]))
    result = publish(root, "task01", staged(tmp_path / "second", ["02-second"]))
    assert Path(result["taskset"]) == generated
    assert not (generated / "01-first").exists()
    assert (generated / "02-second/task.toml").is_file()
    assert discover(generated) == [{"id": "02-second", "path": "02-second"}]
    assert not (generated / "taskset.json").exists()
    assert (family / "build.py").read_text() == "authored generator"
    monkeypatch.setattr(artifacts, "docker", lambda *args: "")
    preview = artifacts.clean(root, "task01", dry_run=True)
    assert str(family) not in preview["outputs"]
    assert (generated / "02-second/task.toml").is_file()
    artifacts.clean(root, "task01")
    assert not (generated / "02-second").exists()
    assert {p.name for p in family.iterdir()} == {"catalog", "build.py", "manifest.yaml"}
    assert (family / "catalog/01-authored/task.yaml").read_text() == "authored definition"
    assert artifacts.clean(root, "task01")["outputs"] == []


def test_publish_rejects_unowned_directory_before_changing_current_tasks(repository, tmp_path):
    root, _ = repository
    generated = root / "generated/task01"
    publish(root, "task01", staged(tmp_path / "first", ["01-first"]))
    (generated / "02-second").mkdir()
    (generated / "02-second/manual.txt").write_text("preserve")
    with pytest.raises(ValueError, match="unowned task directory"):
        publish(root, "task01", staged(tmp_path / "second", ["02-second"]))
    assert (generated / "01-first/task.toml").is_file()
    assert (generated / "02-second/manual.txt").read_text() == "preserve"


def test_publish_preflights_source_names(repository, tmp_path):
    root, family = repository
    with pytest.raises(ValueError, match="numbered directory"):
        publish(root, "task01", staged(tmp_path / "bad", ["catalog"]))
    assert (family / "catalog/01-authored/task.yaml").is_file()


def test_task_family_directory_cannot_be_registered_for_recursive_cleanup(repository):
    root, family = repository
    with pytest.raises(ValueError, match="authored task-family"):
        artifacts.track_output(root, "task01", family)


def test_discovery_uses_current_task_metadata_and_rejects_duplicate_ids(tmp_path):
    root = staged(tmp_path / "tasks", ["01-first", "02-second"])
    for name in ("01-first", "02-second"):
        (root / name / "task.toml").write_text(f'[metadata]\ntask_id = "world/{name}"\n')
    assert [task["id"] for task in discover(root)] == ["world/01-first", "world/02-second"]
    (root / "02-second/task.toml").write_text('[metadata]\ntask_id = "world/01-first"\n')
    with pytest.raises(ValueError, match="duplicate task IDs"):
        discover(root)


def test_discovery_requires_generated_tasks(tmp_path):
    with pytest.raises(ValueError, match="No Harbor tasks"):
        discover(tmp_path)
