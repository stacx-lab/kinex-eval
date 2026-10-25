"""Archive protocol evidence and preserve RoboEnv spectator recording status."""

import hashlib
import json
import tarfile

import pytest

from rlebench2 import recording as module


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
    (directory / "manifest.json").write_text(json.dumps({
        "complete": True, "files": {"camera_0.mp4": "absent"}}))
    assert module.recording_status(tmp_path)["complete"] is False


@pytest.mark.parametrize("missing", [None, "head", "hand"])
def test_three_view_recording_exports_every_view_and_rejects_missing_video(tmp_path, missing):
    episode, output = tmp_path / "episode", tmp_path / "out"
    directory = episode / "evidence/recording"
    directory.mkdir(parents=True)
    output.mkdir()
    names = ["third_person", "head", "hand"]
    manifest = {"schema": "roboenv/recording/1", "status": "complete", "state": "closed",
                "views": [{"name": name} for name in names], "fps": 10, "error": None,
                "captured_samples": 3, "accepted_samples": 3, "received_samples": 3,
                "represented_samples": 3, "dropped_samples": 0, "encoded_frames": 3}
    (directory / "manifest.json").write_text(json.dumps(manifest))
    for name in names:
        if name != missing:
            (directory / f"{name}.mp4").write_bytes(f"{name} video".encode())
    result = module.export_evidence(episode, output, recording=True)
    assert result["recording"]["complete"] is (missing is None)
    assert result["recording"]["manifest"] == manifest
    if missing is None:
        assert [v["path"] for v in result["recording"]["videos"]] == [
            f"recording/{name}.mp4" for name in names]
    else:
        assert f"Missing spectator video: {missing}" in result["recording"]["error"]
    with tarfile.open(output / "evidence.tar.gz") as archive:
        for name in names:
            member = f"episode/evidence/recording/{name}.mp4"
            assert (member in archive.getnames()) is (name != missing)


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


def test_protocol_rejects_undeclared_t2_views_but_other_protocols_can_use_one_view(tmp_path):
    directory = tmp_path / "recording"
    directory.mkdir()
    manifest = {"schema": "roboenv/recording/1", "status": "complete", "state": "closed",
                "views": [{"name": "third_person"}], "fps": 10, "error": None,
                "captured_samples": 3, "accepted_samples": 3, "received_samples": 3,
                "represented_samples": 3, "dropped_samples": 0, "encoded_frames": 3}
    (directory / "manifest.json").write_text(json.dumps(manifest))
    (directory / "third_person.mp4").write_bytes(b"video")
    assert module.recording_status(tmp_path)["complete"]
    required = ["third_person", "head", "hand"]
    report = module.recording_status(tmp_path, required_views=required)
    assert not report["complete"]
    assert "head" in report["error"] and "hand" in report["error"]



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


@pytest.mark.parametrize("status,missing", [("complete", False), ("incomplete", False), ("complete", True)])
def test_spectator_status_preserves_native_manifest(tmp_path, status, missing):
    directory = tmp_path / "recording"
    directory.mkdir()
    manifest = {"schema": "roboenv/recording/1", "status": status, "state": "closed",
                "views": [{"name": "front"}], "fps": 10, "captured_samples": 3,
                "dropped_samples": 1, "encoded_frames": 4, "error": None}
    (directory / "manifest.json").write_text(json.dumps(manifest))
    if not missing:
        (directory / "front.mp4").write_bytes(b"native spectator video")
    report = module.recording_status(tmp_path)
    assert report["complete"] is False  # One source sample was dropped.
    if not missing:
        assert report["encoder_complete"] is (status == "complete")
        assert report["source_samples_complete"] is False
    assert report["video_available"] is (not missing)
    assert report["manifest"] == manifest
    assert "replay_supported" not in report
    assert "playback_kind" not in report


@pytest.mark.parametrize("captured,received,represented,dropped,expected", [
    (3, 3, 3, 0, True), (3, 3, 2, 0, False), (3, 2, 2, 1, False),
    (3, 3, None, 0, None),
])
def test_source_retention_is_not_encoder_completion(tmp_path, captured, received,
                                                   represented, dropped, expected):
    manifest = {"captured_samples": captured, "accepted_samples": received,
                "received_samples": received, "represented_samples": represented,
                "dropped_samples": dropped, "encoded_frames": 6}
    report = module.recording_sample_status(tmp_path, manifest)
    assert report["source_samples_complete"] is expected
    assert report["source_sample_coverage"] == (
        represented / captured if represented is not None else None
    )


@pytest.mark.parametrize("bad", [False, True])
def test_legacy_timeline_counts_samples_instead_of_hold_frames(tmp_path, bad):
    manifest = {"captured_samples": 2, "accepted_samples": 2, "received_samples": 2,
                "dropped_samples": 0, "encoded_frames": 6, "end_time_s": .5}
    rows = [{"source_time_s": 0, "frame_start": 0, "frame_stop": 5},
            {"source_time_s": .5, "frame_start": 4 if bad else 5, "frame_stop": 6}]
    (tmp_path / "frames.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    if bad:
        with pytest.raises(ValueError, match="timeline"):
            module.recording_sample_status(tmp_path, manifest)
    else:
        assert module.recording_sample_status(tmp_path, manifest) == {
            "source_samples_complete": True, "source_sample_coverage": 1.0,
            "represented_samples": 2,
        }


@pytest.mark.parametrize("tamper", [None, "checksum", "identity", "symlink"])
def test_terminal_evidence_is_bound_and_exported_without_recording(tmp_path, tamper):
    evidence, output = tmp_path / "episode", tmp_path / "out"
    directory = evidence / "evidence"
    directory.mkdir(parents=True)
    output.mkdir()
    terminal = {"task": "robodojo/build-tower", "seed": 0, "status": {"session": "s"},
                "verdict": {"completed": False, "budget": {"used": 10}}}
    snapshot = directory / "native-episode.json"
    snapshot.write_text('{"state": {}}')
    snapshot_entry = {"path": snapshot.name, "complete": True,
                      "sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest()}
    diagnostic = directory / "native-diagnostics.json"
    diagnostic.write_text(json.dumps({
        "schema": "roboenv/native-diagnostics/1", "complete": True,
        "session": "s", "task": terminal["task"], "seed": 1 if tamper == "identity" else 0,
        "verdict": terminal["verdict"], "budget": terminal["verdict"]["budget"],
        "observation": snapshot_entry,
    }))
    terminal["evidence"] = {
        "schema": "roboenv/terminal-evidence/1", "complete": True,
        "files": {snapshot.name: snapshot_entry, diagnostic.name: {
            "path": diagnostic.name, "complete": True,
            "sha256": hashlib.sha256(diagnostic.read_bytes()).hexdigest(),
        }},
    }
    (directory / "terminal.json").write_text(json.dumps(terminal))
    if tamper == "checksum":
        snapshot.write_text("changed")
    if tamper == "symlink":
        snapshot.rename(tmp_path / "elsewhere")
        snapshot.symlink_to(tmp_path / "elsewhere")
    result = module.export_evidence(evidence, output)
    status = result["terminal_evidence"]
    assert status["available"] and status["complete"] is (tamper is None)
    assert result["evidence"]["complete"]  # Diagnostic errors do not discard native evidence.
    if tamper is None:
        assert (output / diagnostic.name).read_bytes() == diagnostic.read_bytes()
    else:
        assert status["error"] and not (output / diagnostic.name).exists()
    with tarfile.open(output / "evidence.tar.gz") as archive:
        saved = json.load(archive.extractfile("episode/evidence/terminal.json"))
        assert saved["verdict"] == terminal["verdict"]


def test_historical_terminal_evidence_is_not_reinterpreted(tmp_path):
    (tmp_path / "terminal.json").write_text('{"verdict": {"completed": false}}')
    assert module.terminal_evidence_status(tmp_path, tmp_path) == {
        "available": False, "complete": False}
