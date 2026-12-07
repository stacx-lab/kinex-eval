"""Archive protocol evidence and preserve kinex-sim spectator recording status."""

import json
import tarfile

import pytest

from kinex_eval import recording as module


@pytest.mark.parametrize("resources", ["tools", "skills", ".kinex/tools", ".kinex/skills"])
def test_workspace_versions_do_not_follow_links(tmp_path, resources):
    workspace = tmp_path / "workspace"
    (workspace / resources).mkdir(parents=True)
    tool = workspace / resources / "controller.py"
    tool.write_text("first")
    (workspace / "instruction.md").write_text("goal")
    secret = tmp_path / "secret"
    secret.write_text("never archive")
    (workspace / resources / "link").symlink_to(secret)
    before = tmp_path / "private/previous.json"
    first = module.snapshot(workspace, tmp_path / "one", before)
    assert first["added"] == sorted(["instruction.md", f"{resources}/controller.py"])
    assert first["skipped_symlinks"] == [f"{resources}/link"]
    tool.write_text("second")
    second = module.snapshot(workspace, tmp_path / "two", before)
    assert second["modified"] == [f"{resources}/controller.py"]
    assert second["added"] == []
    assert tool.read_text() == "second"
    with tarfile.open(tmp_path / "two/workspace.tar.gz") as archive:
        assert set(archive.getnames()) == {"instruction.md", f"{resources}/controller.py"}
        assert archive.extractfile(f"{resources}/controller.py").read() == b"second"


def test_recording_completeness_is_separate_from_reward(tmp_path):
    assert module.recording_status(tmp_path)["complete"] is False
    directory = tmp_path / "recording"
    directory.mkdir()
    (directory / "recording.json").write_text(json.dumps({
        "schema": "kinex-sim/recording/1", "state": "complete",
        "views": {"front": {"received": 1, "segments": [{"file": "front.mp4", "frames": 1}]}}}))
    report = module.recording_status(tmp_path)
    assert report["complete"] is False and "segment" in report["error"]


@pytest.mark.parametrize("recording", [False, True])
def test_evidence_export_keeps_native_files_and_honors_recording_switch(tmp_path, monkeypatch, recording):
    evidence, output = tmp_path / "episode", tmp_path / "out"
    output.mkdir()
    (evidence / "evidence/recording").mkdir(parents=True)
    (evidence / "evidence/terminal.json").write_text("native verdict")
    (evidence / "evidence/recording/camera.mp4").write_bytes(b"recorded video")
    for name in ("cache", "data", "tmp"):
        (evidence / "evidence" / name).mkdir()
        (evidence / "evidence" / name / "worker-data").write_bytes(b"runtime scratch")
    link = evidence / "evidence/audio-runtime"
    link.symlink_to(tmp_path / "expired-worker-directory", target_is_directory=True)
    def inspect(_, **kwargs):
        assert recording, "Disabled recording must not load recording APIs"
        return {"complete": True}
    monkeypatch.setattr(module, "recording_status", inspect)
    result = module.export_evidence(evidence, output, recording=recording)
    assert result["evidence"]["complete"]
    assert result["recording"]["enabled"] is recording
    with tarfile.open(output / "evidence.tar.gz") as archive:
        assert archive.extractfile("episode/evidence/terminal.json").read() == b"native verdict"
        assert ("episode/evidence/recording/camera.mp4" in archive.getnames()) is recording
        assert not any(name.startswith(("episode/evidence/cache", "episode/evidence/data", "episode/evidence/tmp"))
                       for name in archive.getnames())
        archive.extractall(output / "unpacked", filter="data")
        assert not (output / "unpacked/episode/evidence/audio-runtime").is_symlink()
    assert link.is_symlink()
    assert not (output / "evidence.tar.gz.partial").exists()


def test_video_validation_deadline_preserves_finished_evidence_archive(tmp_path, monkeypatch):
    import signal
    import time

    evidence, output = tmp_path / "episode", tmp_path / "out"
    (evidence / "evidence").mkdir(parents=True)
    output.mkdir()
    (evidence / "evidence/terminal.json").write_bytes(b"native verdict")

    def slow_validation(_, **kwargs):
        assert (output / "evidence.tar.gz").is_file()
        time.sleep(1)
        return {"complete": True}

    monkeypatch.setattr(module, "recording_status", slow_validation)
    previous = signal.getsignal(signal.SIGALRM)
    result = module.export_evidence(evidence, output, recording=True, timeout=.1)
    assert result["evidence"]["complete"] and "error" not in result["evidence"]
    assert not result["recording"]["complete"]
    assert "TimeoutError" in result["recording"]["error"]
    with tarfile.open(output / "evidence.tar.gz") as archive:
        assert archive.extractfile("episode/evidence/terminal.json").read() == b"native verdict"
    assert signal.getsignal(signal.SIGALRM) == previous
    assert signal.getitimer(signal.ITIMER_REAL) == (0, 0)
