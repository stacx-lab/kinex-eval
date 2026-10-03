"""Archive only protocol resources and reject incomplete recording evidence."""

import json
import tarfile

import pytest

from rlebench2 import recording as module


def test_workspace_versions_do_not_follow_links(tmp_path):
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


def test_recording_completeness_is_separate_from_reward(tmp_path):
    pytest.importorskip("roboenv.recording")
    assert module.recording_status(tmp_path)["complete"] is False
    directory = tmp_path / "recording"
    directory.mkdir()
    (directory / "manifest.json").write_text(json.dumps({
        "complete": True, "files": {"camera_0.mp4": "absent"}}))
    assert module.recording_status(tmp_path)["complete"] is False


@pytest.mark.parametrize("failure", [None, "archive", "inspect", "hash", "render", "verdict", "edit"])
def test_media_uses_roboenv_and_keeps_failures_separate_from_native_verdict(
    tmp_path, monkeypatch, failure
):
    pytest.importorskip("roboenv.recording")
    from rlebench2 import media

    step = tmp_path / "step"
    (step / "verifier").mkdir(parents=True)
    verdict = {"valid": True, "success": True}
    (step / "verifier/episode.json").write_text(json.dumps(verdict))
    source = tmp_path / "source"
    (source / "episode/evidence/recording").mkdir(parents=True)
    (source / "episode/evidence/recording/manifest.json").write_text("{}")
    with tarfile.open(step / "verifier/evidence.tar.gz", "w:gz") as archive:
        archive.add(source / "episode", arcname="episode")
    if failure == "archive":
        (step / "verifier/evidence.tar.gz").write_bytes(b"truncated archive")
    calls = []
    def inspect(_):
        if failure == "inspect":
            raise ValueError("Invalid recording manifest")
        return {"complete": True}

    monkeypatch.setattr(media, "inspect_recording", inspect)
    if failure == "hash":
        def digest(_):
            raise OSError("Cannot read evidence archive")
        monkeypatch.setattr(media, "file_digest", digest)

    def render(recording, output, **kwargs):
        assert recording == tmp_path / "output/owner/episode/evidence/recording"
        assert kwargs["image"] == "fixture:image" and kwargs["allow_command_replay"]
        calls.append("render")
        if failure == "render":
            raise RuntimeError("fixture render failed")
        return {"passed": True, "native_success": failure != "verdict"}

    def edit(replay, output, title, **kwargs):
        calls.append("edit")
        assert kwargs["speed"] == 1 and kwargs["fps"] is None
        if failure == "edit":
            raise RuntimeError("fixture edit failed")
        return {"sha256": "fixture edited video"}

    monkeypatch.setattr(media, "render_recording", render)
    monkeypatch.setattr(media, "edit", edit)
    if failure:
        with pytest.raises((ValueError, RuntimeError, OSError, tarfile.TarError)):
            media.build_episode(step, tmp_path / "output", image="fixture:image",
                                allow_command_replay=True)
    else:
        media.build_episode(step, tmp_path / "output", image="fixture:image",
                            allow_command_replay=True)
    report = json.loads((tmp_path / "output/media.json").read_text())
    assert report["native_verdict"] == verdict
    assert report["media_status"] == ("failed" if failure else "available")
    assert calls == ([] if failure in {"archive", "inspect", "hash"} else
                     ["render"] if failure in {"render", "verdict"} else ["render", "edit"])
    assert json.loads((step / "verifier/episode.json").read_text()) == verdict


@pytest.mark.parametrize("recording", [False, True])
def test_evidence_export_keeps_native_files_and_honors_recording_switch(tmp_path, monkeypatch, recording):
    evidence, output = tmp_path / "episode", tmp_path / "out"
    output.mkdir()
    (evidence / "evidence/recording").mkdir(parents=True)
    (evidence / "evidence/terminal.json").write_text("native verdict")
    (evidence / "evidence/recording/states.f64").write_bytes(b"recorded states")
    for name in ("cache", "tmp"):
        (evidence / "evidence" / name).mkdir()
        (evidence / "evidence" / name / "worker-data").write_bytes(b"runtime scratch")
    link = evidence / "evidence/audio-runtime"
    link.symlink_to(tmp_path / "expired-worker-directory", target_is_directory=True)
    def inspect(_):
        assert recording, "Disabled recording must not load recording APIs"
        return {"complete": True}
    monkeypatch.setattr(module, "recording_status", inspect)
    result = module.export_evidence(evidence, output, recording=recording)
    assert result["evidence"]["complete"]
    assert result["recording"]["enabled"] is recording
    with tarfile.open(output / "evidence.tar.gz") as archive:
        assert archive.extractfile("episode/evidence/terminal.json").read() == b"native verdict"
        assert ("episode/evidence/recording/states.f64" in archive.getnames()) is recording
        assert not any(name.startswith(("episode/evidence/cache", "episode/evidence/tmp"))
                       for name in archive.getnames())
        archive.extractall(output / "unpacked", filter="data")
        assert not (output / "unpacked/episode/evidence/audio-runtime").is_symlink()
    assert link.is_symlink()
    assert not (output / "evidence.tar.gz.partial").exists()


def test_media_rejects_invalid_native_evidence_before_effects(tmp_path):
    pytest.importorskip("roboenv.recording")
    from rlebench2.media import build_episode

    (tmp_path / "step/verifier").mkdir(parents=True)
    (tmp_path / "step/verifier/episode.json").write_text('{"valid": false}')
    with pytest.raises(ValueError, match="valid owner episode"):
        build_episode(tmp_path / "step", tmp_path / "output")
    assert not (tmp_path / "output").exists()
