"""Supplementary episode artifacts; never changes benchmark scoring or sharing."""

import hashlib
import signal
import tarfile
from pathlib import Path

from rlebench2.io import read_json, write_json

PUBLIC_INPUTS = ("instruction.md", "harness.md", ".kinex/workspace.yaml", ".kinex/devices")
LEARNED = ("tools", "skills", "memos", ".kinex/tools", ".kinex/skills", ".kinex/memos")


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
    """Report spectator products without interpreting them as replay evidence."""
    directory = Path(evidence) / "recording"
    result = {"complete": False, "video_available": False}
    try:
        episodes = sorted(path for path in directory.glob("*/manifest.json") if not path.is_symlink())
        if not (directory / "manifest.json").exists() and len(episodes) == 1:
            return bridge_recording_status(episodes[0])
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
                      encoder_complete=manifest.get("status") == "complete"
                      and manifest.get("state") == "closed" and not manifest.get("error")
                      and manifest.get("encoded_frames", 0) > 0)
        result.update(recording_sample_status(directory, manifest))
        result["complete"] = result["encoder_complete"] and result["source_samples_complete"] is True
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def bridge_recording_status(path):
    """RoboBridge saves control-step camera frames and encodes them at episode end."""
    manifest = read_json(path)
    if manifest.get("schema") != "robobridge/recording/2" or manifest.get("episode_id") != path.parent.name:
        raise ValueError("Unknown RoboBridge recording schema")
    prefix = f"recording/{path.parent.name}"
    videos = []
    for view in manifest["views"]:
        name = view["name"]
        if not isinstance(name, str) or not name or Path(name).name != name or view.get("video") != f"{name}.mp4":
            raise ValueError(f"Missing or invalid camera video: {name}")
        video = path.parent / view["video"]
        if video.is_symlink() or not video.is_file() or video.stat().st_size == 0:
            raise ValueError(f"Missing camera video: {name}")
        videos.append({"path": f"{prefix}/{view['video']}", "bytes": video.stat().st_size,
                       "observation_path": view["observation_path"], "fps": view["fps"],
                       "frames": view["frame_count"]})
    available = bool(videos)
    return {"manifest": manifest, "complete": manifest["complete"] is True and available,
            "video_available": available, "videos": videos,
            "sampling": "camera observations after reset and every control step"}


def recording_sample_status(directory, manifest):
    """Distinguish retained source samples from CFR holds and published frames."""
    represented = manifest.get("represented_samples")
    timeline = Path(directory) / "frames.jsonl"
    if timeline.is_file():
        import json

        stop, count, previous_time = 0, 0, -1.0
        for line in timeline.read_text().splitlines():
            frame = json.loads(line)
            start, end, timestamp = frame["frame_start"], frame["frame_stop"], frame["source_time_s"]
            if (type(start) is not int or type(end) is not int or start != stop
                    or end <= start or not isinstance(timestamp, (int, float))
                    or not previous_time < timestamp <= manifest["end_time_s"] + 1e-8):
                raise ValueError("Invalid source recording timeline")
            stop, previous_time = end, timestamp
            count += 1
        if stop != manifest["encoded_frames"] or represented is not None and represented != count:
            raise ValueError("Recording timeline differs from encoder counters")
        represented = count
    captured, accepted, received, dropped = (
        manifest.get(key) for key in
        ("captured_samples", "accepted_samples", "received_samples", "dropped_samples")
    )
    known = all(type(value) is int and value >= 0
                for value in (captured, accepted, received, represented, dropped))
    complete = (captured > 0 and dropped == 0 and captured == accepted == received == represented
                if known else False if type(dropped) is int and dropped > 0 else None)
    coverage = (represented / captured
                if type(captured) is int and captured > 0 and type(represented) is int
                and 0 <= represented <= captured else None)
    return {"source_samples_complete": complete, "source_sample_coverage": coverage,
            "represented_samples": represented}


def terminal_evidence_status(directory, output):
    """Check owner-file bindings and expose the small report beside the archive."""
    result = {"available": False, "complete": False}
    try:
        if (directory / "evidence.msgpack").is_file():
            from robobridge.codec import unpack

            evidence = unpack((directory / "evidence.msgpack").read_bytes())
            return {"available": True, "complete": evidence.get("verdict") is not None,
                    "format": "robobridge/msgpack",
                    "sha256": hashlib.sha256((directory / "evidence.msgpack").read_bytes()).hexdigest()}
        terminal = read_json(directory / "terminal.json")
        manifest = terminal.get("evidence")
        if manifest is None:
            return result  # Historical episodes did not persist final observations.
        result.update(available=True, manifest=manifest)
        if manifest.get("schema") != "roboenv/terminal-evidence/1":
            raise ValueError("Unknown terminal evidence schema")
        files = manifest["files"]
        snapshots = {"native-episode.json", "final-observation.json"} & files.keys()
        if len(snapshots) != 1 or files.keys() - snapshots - {"native-diagnostics.json"}:
            raise ValueError("Unexpected terminal evidence files")
        for name, entry in files.items():
            if not entry.get("complete"):
                raise ValueError(f"Owner did not finish saving {name}")
            path = directory / name
            if entry.get("path") != name or path.is_symlink() or not path.is_file():
                raise ValueError(f"Missing owner evidence file: {name}")
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != entry.get("sha256"):
                raise ValueError(f"Owner evidence checksum mismatch: {name}")
        if "native-diagnostics.json" in files:
            path = directory / "native-diagnostics.json"
            detail = read_json(path)
            snapshot = files[next(iter(snapshots))]
            if (detail.get("schema") != "roboenv/native-diagnostics/1"
                    or detail.get("task") != terminal["task"]
                    or detail.get("seed") != terminal["seed"]
                    or detail.get("session") != terminal["status"]["session"]
                    or detail.get("verdict") != terminal["verdict"]
                    or detail.get("budget") != terminal["verdict"]["budget"]
                    or detail.get("observation") != snapshot):
                raise ValueError("Diagnostic identity differs from terminal evidence")
            (output / path.name).write_bytes(path.read_bytes())
            result.update(diagnostics_path=path.name,
                          diagnostics_complete=detail.get("complete", False))
        result["complete"] = manifest.get("complete") is True
    except TimeoutError:
        raise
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
        # RoboBridge's per-step lossless PNGs stay in the owner volume; videos are exported.
        if (parts[:3] == ("episode", "evidence", "recording") and len(parts) == 6
                and parts[4].startswith("view-") and parts[5].endswith(".png")):
            return None
        return member

    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        result["terminal_evidence"] = terminal_evidence_status(evidence / "evidence", output)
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
