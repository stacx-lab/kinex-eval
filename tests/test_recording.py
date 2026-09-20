"""Archive only protocol resources and reject incomplete recording evidence."""

import importlib
import json


def test_workspace_versions_do_not_follow_links(family, tmp_path):
    module = importlib.import_module(family.__package__ + ".harness.recording")
    workspace = tmp_path / "workspace"
    (workspace / "tools").mkdir(parents=True)
    tool = workspace / "tools/controller.py"
    tool.write_text("first")
    (workspace / "instruction.md").write_text("goal")
    secret = tmp_path / "secret"
    secret.write_text("never archive")
    (workspace / "tools/link").symlink_to(secret)
    before = tmp_path / "private/previous.json"
    first = module.snapshot(workspace, tmp_path / "one", before)
    assert first["added"] == ["instruction.md", "tools/controller.py"]
    assert first["skipped_symlinks"] == ["tools/link"]
    tool.write_text("second")
    second = module.snapshot(workspace, tmp_path / "two", before)
    assert second["modified"] == ["tools/controller.py"]
    assert second["added"] == []
    assert tool.read_text() == "second"


def test_recording_completeness_is_separate_from_reward(family, tmp_path):
    module = importlib.import_module(family.__package__ + ".harness.recording")
    assert module.recording_status(tmp_path)["complete"] is False
    directory = tmp_path / "recording"
    directory.mkdir()
    (directory / "manifest.json").write_text(json.dumps({
        "complete": True, "files": {"camera_0.mp4": "absent"}}))
    assert module.recording_status(tmp_path)["complete"] is False
