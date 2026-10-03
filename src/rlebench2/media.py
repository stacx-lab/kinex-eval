"""Post-episode media orchestration; simulator behavior stays in RoboEnv."""

import json
import tarfile
from pathlib import Path

from roboenv.media import edit
from roboenv.recording import file_digest, inspect_recording, render_recording

from .io import write_json


def build_episode(step, output, *, image=None, interpreter=None, gpu="0",
                  height=1080, stride=1, cameras=None, allow_command_replay=False,
                  title=None, speed=1, fps=None):
    step, output = Path(step), Path(output)
    verdict = json.loads((step / "verifier/episode.json").read_text())
    if verdict.get("valid") is not True:
        raise ValueError("Media requires valid owner episode evidence")
    output.mkdir(parents=True, exist_ok=False)
    report = {"native_verdict": verdict, "media_status": "not_rendered"}
    write_json(output / "media.json", report)
    try:
        archive_path = step / "verifier/evidence.tar.gz"
        with tarfile.open(archive_path) as archive:
            archive.extractall(output / "owner", filter="data")
        recording = output / "owner/episode/evidence/recording"
        report["recording"] = inspect_recording(recording)
        report["evidence_sha256"] = file_digest(archive_path)
        playback = render_recording(
            recording, output / "hd", image=image, interpreter=interpreter, gpu=gpu,
            height=height, stride=stride, cameras=cameras,
            allow_command_replay=allow_command_replay,
        )
        report["playback"] = playback
        if playback.get("passed") is not True or playback["native_success"] is not verdict["success"]:
            raise ValueError("Rendered media differs from its native verdict")
        receipt = edit(output / "hd/replay", output / "edited.mp4",
                       title or f"{step.name} | {'SUCCESS' if verdict['success'] else 'UNSUCCESSFUL'}",
                       speed=speed, fps=fps)
        report.update(media_status="available", media=receipt)
    except Exception as error:
        report.update(media_status="failed", media_error=f"{type(error).__name__}: {error}")
        write_json(output / "media.json", report)
        raise
    write_json(output / "media.json", report)
    return report
