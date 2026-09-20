"""Supplementary episode artifacts; never changes benchmark scoring or sharing."""

import hashlib
import tarfile
from pathlib import Path

from rlebench2.io import read_json, write_json

PUBLIC_INPUTS = ("instruction.md", "harness.md", ".kinex/workspace.yaml", ".kinex/devices")
LEARNED = ("tools", "skills", "memos", ".kinex/tool", ".kinex/skill", ".kinex/memos")


def snapshot(workspace, output, previous):
    workspace, output, previous = Path(workspace), Path(output), Path(previous)
    output.mkdir(parents=True, exist_ok=True)
    files, skipped = {}, []
    with tarfile.open(output / "workspace.tar.gz", "w:gz") as archive:
        for name in (*PUBLIC_INPUTS, *LEARNED):
            source = workspace / name
            entries = sorted(source.rglob("*")) if source.is_dir() and not source.is_symlink() else [source]
            for path in entries:
                relative = path.relative_to(workspace).as_posix()
                if path.is_symlink():
                    skipped.append(relative)
                    continue
                if not path.is_file() or any(parent.is_symlink() for parent in path.parents):
                    continue
                files[relative] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                                   "bytes": path.stat().st_size}
                archive.add(path, arcname=relative, recursive=False)
    before = read_json(previous).get("files", {}) if previous.is_file() else {}
    report = {"schema": "rlebench/episode-workspace/1", "files": files,
              "scope": [*PUBLIC_INPUTS, *LEARNED], "skipped_symlinks": skipped,
              "added": sorted(files.keys() - before.keys()),
              "removed": sorted(before.keys() - files.keys()),
              "modified": sorted(k for k in files.keys() & before.keys() if files[k] != before[k])}
    write_json(output / "workspace.json", report)
    write_json(previous, report)
    return report


def recording_status(evidence):
    manifest = Path(evidence) / "recording/manifest.json"
    if not manifest.is_file():
        return {"complete": False, "reason": "owner recording manifest missing"}
    data = read_json(manifest)
    required = {"model.mjb", "model.xml", "states.f64", "timeline.jsonl", "commands.jsonl",
                "video-frames.json", "camera_0.mp4", "camera_1.mp4"}
    missing = sorted(required - data.get("files", {}).keys())
    for name, expected in data.get("files", {}).items():
        path = manifest.parent / name
        if (Path(name).name != name or not path.is_file()
                or hashlib.sha256(path.read_bytes()).hexdigest() != expected):
            missing.append(name)
    return {"complete": data.get("complete") is True and not missing and data.get("states", 0) > 0,
            "invalid_files": missing, "states": data.get("states"),
            "video_frames": data.get("video_frames"), "camera_size": data.get("camera_size")}
