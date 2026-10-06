"""Supplementary episode artifacts; never changes benchmark scoring or sharing."""

import hashlib
import signal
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
    """Report RoboEnv's spectator products without interpreting them as replay evidence."""
    directory = Path(evidence) / "recording"
    result = {"complete": False, "video_available": False}
    try:
        manifest = read_json(directory / "manifest.json")
        if manifest.get("schema") != "roboenv/recording/1":
            raise ValueError("Unknown RoboEnv recording schema")
        result["manifest"] = manifest
        views = manifest.get("views")
        if not isinstance(views, list) or not views:
            raise ValueError("Recording has no spectator views")
        videos = []
        for view in views:
            name = view["name"]
            if not isinstance(name, str) or not name or Path(name).name != name:
                raise ValueError("Invalid spectator view name")
            path = directory / f"{name}.mp4"
            if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
                raise ValueError(f"Missing spectator video: {name}")
            videos.append({"path": f"recording/{name}.mp4", "bytes": path.stat().st_size})
        result.update(videos=videos, video_available=True,
                      complete=manifest.get("status") == "complete"
                      and manifest.get("state") == "closed" and not manifest.get("error")
                      and manifest.get("encoded_frames", 0) > 0)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def export_evidence(evidence, output, *, recording=False, timeout=300):
    """Bound optional artifact work after the verifier has saved its verdict.

    Called by the Linux verifier's main thread. A partial archive is retained
    on failure; only a fully closed archive receives the final filename.
    """
    evidence, output = Path(evidence), Path(output)
    result = {"recording": {"enabled": recording},
              "evidence": {"complete": False, "path": "evidence.tar.gz"}}

    def expired(*_):
        raise TimeoutError(f"Evidence export exceeded {timeout:g} seconds")

    def include(member):
        parts = Path(member.name).parts
        omitted = {"cache", "tmp"} | ({"recording"} if not recording else set())
        # Worker caches and temporary links are not portable episode evidence.
        if member.issym() or (parts[:2] == ("episode", "evidence")
                             and len(parts) > 2 and parts[2] in omitted):
            return None
        return member

    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        if recording:
            result["recording"]["complete"] = False
            try:
                result["recording"].update(recording_status(evidence / "evidence"))
            except TimeoutError:
                raise
            except Exception as exc:
                result["recording"].update(complete=False, error=f"{type(exc).__name__}: {exc}")
        pending = output / "evidence.tar.gz.partial"
        with tarfile.open(pending, "w:gz", compresslevel=1) as archive:
            archive.add(evidence, arcname="episode", filter=include)
        pending.rename(output / "evidence.tar.gz")
        result["evidence"]["complete"] = True
    except Exception as exc:
        result["evidence"]["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    return result
