"""Opt-in owner feedback shares no privileged scene information."""

import importlib
import stat
import tarfile
from pathlib import Path

import pytest
import yaml

from rlebench2.families import load
from rlebench2.io import read_json, write_json

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def family():
    return load(ROOT, "task02")


@pytest.fixture
def feedback():
    return importlib.import_module("rlebench2.native_tasks.feedback")


def test_feedback_is_whitelisted_and_published_only_after_advance(feedback, tmp_path):
    report = {"episode": 1, "valid": True, "success": False, "reason": "stopped",
              "steps": 123, "step_limit": 5000, "private_seed": 77,
              "predicate_detail": {"object_pose": [1, 2, 3]}, "error": "private detail"}
    expected = {"schema": "rlebench/previous-episode-result/1", "previous_episode": 1,
                "valid": True, "success": False, "reason": "stopped",
                "used_native_steps": 123, "native_step_limit": 5000}
    assert feedback.previous_result(report) == expected
    public = tmp_path / "public"
    (public / "episode_02").mkdir(parents=True)
    write_json(public / "current.json", {"episode": 1, "directory": "episode_01"})
    with pytest.raises(ValueError, match="advanced"):
        feedback.publish_previous_result(tmp_path, report)
    write_json(public / "current.json", {"episode": 2, "directory": "episode_02"})
    path = feedback.publish_previous_result(tmp_path, report)
    assert read_json(path) == expected
    assert stat.S_IMODE(path.stat().st_mode) == 0o444
    for bad in ({"valid": False}, {"reason": "private_failure_detail"}, {"success": True}):
        with pytest.raises(ValueError):
            feedback.previous_result({**report, **bad})


def test_memory_reset_clears_entire_marked_workspace_without_following_links(feedback, tmp_path):
    workspace, outside = tmp_path / "workspace", tmp_path / "outside"
    (workspace / ".kinex/python").mkdir(parents=True)
    (workspace / "untracked-controller.py").write_text("retained code")
    outside.mkdir()
    (outside / "evidence.txt").write_text("preserve")
    (workspace / "external").symlink_to(outside, target_is_directory=True)
    marker = tmp_path / "owner/marker.json"
    archive = tmp_path / "workspace-full.tar.gz"
    write_json(marker, {"schema": "rlebench/generated-workspace/1", "path": str(outside)})
    with pytest.raises(ValueError, match="unmarked"):
        feedback.reset_generated_workspace(workspace, marker, archive)
    write_json(marker, {"schema": "rlebench/generated-workspace/1", "path": str(workspace)})
    feedback.reset_generated_workspace(workspace, marker, archive)
    assert not list(workspace.iterdir())
    assert (outside / "evidence.txt").read_text() == "preserve"
    with tarfile.open(archive) as snapshot:
        assert snapshot.extractfile("workspace/untracked-controller.py").read() == b"retained code"
        assert snapshot.getmember("workspace/external").issym()
        assert "workspace/external/evidence.txt" not in snapshot.getnames()


def test_feedback_and_reset_require_new_protocol_and_benchmark_version(family, tmp_path):
    baseline = family.configuration().as_dict()
    baseline["version"] = "0.2.0"  # The historical benchmark predates opt-in feedback.
    assert "version" not in baseline["protocol"]
    path = tmp_path / "manifest.yaml"
    baseline["protocol"].update(previous_episode_feedback=True, memory_retention="reset")
    path.write_text(yaml.safe_dump(baseline))
    with pytest.raises(ValueError, match="episodic-learning-v2"):
        family.configuration(path)
    baseline["protocol"]["version"] = "episodic-learning-v2"
    path.write_text(yaml.safe_dump(baseline))
    with pytest.raises(ValueError, match="benchmark version"):
        family.configuration(path)
    baseline["version"] = "0.3.0"
    path.write_text(yaml.safe_dump(baseline))
    assert family.configuration(path).protocol.memory_retention == "reset"


@pytest.mark.parametrize("failure", [None, "native", "reset", "feedback"])
def test_verifier_transition_is_gated_after_native_validation(tmp_path, monkeypatch, failure):
    verify = importlib.import_module("rlebench2.native_tasks.verify")
    root, output, config = tmp_path / "owner", tmp_path / "logs", tmp_path / "protocol.json"
    (root / "private/episode_01/evidence").mkdir(parents=True)
    write_json(config, {"episodes": 2, "seeds": [0, 1], "initial_state_indices": [0, 1],
        "suite": "libero_10", "task_id": 5, "max_steps": 5000,
        "version": "episodic-learning-v2", "previous_episode_feedback": True,
        "memory_retention": "reset", "episode_specs": [{"task": {"backend": "libero"}}]})
    events = []
    monkeypatch.setattr("sys.argv", ["verify", "1", "--root", str(root), "--out", str(output),
                                    "--config", str(config)])
    monkeypatch.setattr(verify, "stop_agent_processes", lambda: events.append("kill"))
    monkeypatch.setattr(verify, "snapshot", lambda *args: events.append("snapshot"))
    monkeypatch.setattr(verify, "recording_status", lambda *args: {"complete": True})

    def owner(_root, operation, _episode):
        events.append(operation)
        return {}

    def validate(*args, **kwargs):
        events.append("validate")
        if failure == "native":
            raise ValueError("invalid native evidence")
        return {"success": False, "reason": "stopped", "steps": 20, "step_limit": 5000}

    def reset(*args):
        events.append("reset")
        if failure == "reset":
            raise OSError("archive unavailable")

    def publish(*args):
        events.append("feedback")
        if failure == "feedback":
            raise OSError("feedback unavailable")

    monkeypatch.setattr(verify, "owner_command", owner)
    monkeypatch.setattr(verify, "validate_episode", validate)
    monkeypatch.setattr(verify, "reset_generated_workspace", reset)
    monkeypatch.setattr(verify, "publish_previous_result", publish)
    assert verify.main() == (0 if failure is None else 1)
    report, reward = read_json(output / "episode.json"), read_json(output / "reward.json")
    assert report["valid"] is (failure != "native")
    assert reward["valid"] == (1.0 if failure is None else 0.0)
    if failure == "native":
        assert events == ["kill", "snapshot", "finish", "validate"]
    elif failure == "reset":
        assert events == ["kill", "snapshot", "finish", "validate", "reset"]
    else:
        assert events == ["kill", "snapshot", "finish", "validate", "reset", "advance", "feedback"]
