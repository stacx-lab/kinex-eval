"""Supplementary episode artifacts; never changes benchmark scoring or sharing."""

import hashlib
import json
import math
import signal
import subprocess
import tarfile
from fractions import Fraction
from pathlib import Path

from rlebench2.io import read_json, write_json

PUBLIC_INPUTS = ("instruction.md", "harness.md", ".kinex/workspace.yaml", ".kinex/devices",
                 ".kinex/kinex.json")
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


def recording_status(evidence, *, required_views=()):
    """Report spectator products without interpreting them as replay evidence."""
    directory = Path(evidence) / "recording"
    result = {"complete": False, "video_available": False}
    try:
        if (directory / "recording.json").is_file():
            from .task_harness.ros_recording import recording_status as ros_recording_status

            return ros_recording_status(directory, required_views=required_views)
        episodes = sorted(path for path in directory.glob("*/manifest.json") if not path.is_symlink())
        if not (directory / "manifest.json").exists() and len(episodes) == 1:
            report = bridge_recording_status(episodes[0])
            available = {v["name"] for v in report.get("manifest", {}).get("views", [])}
            if set(required_views) - available:
                report.update(complete=False, error="Missing protocol-required recording views")
            return report
        manifest = read_json(directory / "manifest.json")
        if manifest.get("schema") != "roboenv/recording/1":
            raise ValueError("Unknown RoboEnv recording schema")
        result["manifest"] = manifest
        views = manifest.get("views")
        if not isinstance(views, list) or not views:
            raise ValueError("Recording has no spectator views")
        names = [v["name"] for v in views]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate spectator views")
        missing = set(required_views) - set(names)
        if missing:
            raise ValueError(f"Missing protocol-required recording views: {', '.join(sorted(missing))}")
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
    except TimeoutError:
        raise
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def bridge_recording_status(path):
    """Check derived videos against retained samples and sealed owner capture."""
    path = Path(path)
    manifest = read_json(path)
    if path.parent.is_symlink() or any((path.parent / name).is_symlink()
                                       for name in ("manifest.json", "capture.json", "samples.jsonl")):
        raise ValueError("Recording metadata must not be symlinks")
    if manifest.get("schema") not in {"robobridge/recording/2", "robobridge/recording/3", "robobridge/recording/4"} or manifest.get("episode_id") != path.parent.name:
        raise ValueError("Unknown RoboBridge recording schema")
    prefix = f"recording/{path.parent.name}"
    views = manifest["views"]
    if not views or len({view["name"] for view in views}) != len(views):
        raise ValueError("Missing or duplicate camera views")
    result = {"manifest": manifest, "complete": False, "video_available": False,
              "videos": [], "source_samples_complete": False,
              "sampling": "camera observations after reset and every control step"}
    try:
        for view in views:
            name = view["name"]
            if not isinstance(name, str) or not name or Path(name).name != name:
                raise ValueError(f"Invalid camera view: {name}")
            partial = path.parent / f"{name}.partial.mp4"
            if (manifest["schema"] == "robobridge/recording/4" and not partial.is_symlink()
                    and partial.is_file() and partial.stat().st_size > 0):
                # Retained bytes are diagnostic artifacts, not verified complete videos.
                result.setdefault("partial_videos", []).append({
                    "path": f"{prefix}/{partial.name}", "bytes": partial.stat().st_size,
                })
        for view in views:
            name = view["name"]
            if view.get("video") != f"{name}.mp4":
                raise ValueError(f"Missing or invalid camera video: {name}")
            video = path.parent / view["video"]
            if video.is_symlink() or not video.is_file() or video.stat().st_size == 0:
                raise ValueError(f"Missing camera video: {name}")
            result["videos"].append({"path": f"{prefix}/{view['video']}", "bytes": video.stat().st_size,
                                     "observation_path": view["observation_path"], "fps": view["fps"],
                                     "channel": view.get("channel", "agent"),
                                     "frames": view["frame_count"]})
        result["video_available"] = True
        if manifest.get("complete") is not True or manifest.get("error"):
            raise ValueError(f"Owner recording incomplete: {manifest.get('error')}")
        result.update(bridge_recording_samples(path.parent, manifest))
        for view in views:
            probe = subprocess.run([
                "ffprobe", "-v", "error", "-threads", "1", "-count_frames",
                "-select_streams", "v:0", "-show_streams", "-of", "json",
                str(path.parent / view["video"]),
            ], capture_output=True, text=True, timeout=60, check=True)
            if probe.stderr.strip():
                raise ValueError(f"Camera video decode failed: {view['name']}")
            stream, = json.loads(probe.stdout)["streams"]
            height, width = view["resolution_hw"]
            if (int(stream["nb_read_frames"]) != view["frame_count"]
                    or (stream["height"], stream["width"]) != (height + height % 2, width + width % 2)
                    or not math.isclose(float(Fraction(stream["avg_frame_rate"])), view["fps"], abs_tol=1e-6)):
                raise ValueError(f"Camera video differs from source samples: {view['name']}")
        result.update(encoder_complete=True, complete=True)
    except TimeoutError:
        raise
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def bridge_recording_samples(directory, manifest):
    """Bind synchronized reset/control samples to the sealed owner terminal snapshot."""
    from robobridge.codec import unpack

    directory = Path(directory)
    sealed = manifest
    streaming = manifest["schema"] == "robobridge/recording/4"
    if manifest["schema"] in {"robobridge/recording/3", "robobridge/recording/4"}:
        payload = (directory / "capture.json").read_bytes()
        capture = json.loads(payload)
        digest = hashlib.sha256(payload).hexdigest()
        sealed = {**capture, "capture_sha256": digest}
        if digest != manifest.get("capture_sha256"):
            raise ValueError("Capture metadata changed after sealing")
        if hashlib.sha256((directory / "samples.jsonl").read_bytes()).hexdigest() != capture["samples_sha256"]:
            raise ValueError("Capture sample index changed after sealing")
        # Only encoding status and per-view derived video paths may change.
        derived = {**manifest, "complete": capture["complete"], "error": capture["error"],
                   "views": [{**v, "video": None} for v in manifest["views"]]}
        if streaming:
            derived.pop("encoding", None)
        if derived != sealed or not capture["complete"] or capture["error"]:
            raise ValueError("Encoded manifest differs from sealed capture")
        for view in capture["views"]:
            if (view.get("channel") not in {"agent", "spectator"}
                    or (view["channel"] == "agent") != isinstance(view.get("observation_path"), str)):
                raise ValueError("Invalid camera channel provenance")
        if capture["spectator_requested"] and not any(v["channel"] == "spectator" for v in capture["views"]):
            raise ValueError("Requested spectator views are missing")
    views = {view["name"]: view for view in manifest["views"]}
    if len(views) != len(manifest["views"]) or not views:
        raise ValueError("Missing or duplicate camera views")
    first = next(iter(views.values()))
    count, fps = first["frame_count"], first["fps"]
    if (type(count) is not int or count < 1 or type(fps) not in (int, float)
            or not math.isfinite(fps) or fps <= 0):
        raise ValueError("Invalid camera sample count or frequency")
    for name, view in views.items():
        if (not isinstance(name, str) or not name or Path(name).name != name
                or view["frame_count"] != count or view["fps"] != fps
                or view["image_convention"] not in {"opengl", "opencv"}
                or len(view["resolution_hw"]) != 2
                or any(type(v) is not int or v <= 0 for v in view["resolution_hw"])):
            raise ValueError("Camera geometry, count or cadence differs between views")
    if manifest.get("samples_file") != "samples.jsonl":
        raise ValueError("Missing camera sample index")
    seen = dict.fromkeys(views, 0)
    with (directory / "samples.jsonl").open() as index:
        for line in index:
            sample = json.loads(line)
            name = sample["view"]
            position = seen[name]
            timestamp = sample["simulation_time_s"]
            ordered = (type(sample.get("frame_index")) is int and sample["frame_index"] == position
                       if streaming else sample["file"] == f"{name}/{position:08d}.png")
            if (not ordered
                    or sample["action_call"] != position or sample["snapshot_id"] != position + 1
                    or type(timestamp) not in (int, float) or not math.isfinite(timestamp)
                    or not math.isclose(timestamp, position / fps, rel_tol=0, abs_tol=1e-6)):
                raise ValueError("Missing, repeated or mistimed camera sample")
            if not streaming:
                frame = directory / sample["file"]
                if frame.is_symlink() or not frame.is_file() or frame.stat().st_size == 0:
                    raise ValueError("Missing retained camera frame")
                if (manifest["schema"] == "robobridge/recording/3"
                        and hashlib.sha256(frame.read_bytes()).hexdigest() != sample["sha256"]):
                    raise ValueError("Source frame changed after sealing")
            seen[name] += 1
    if any(n != count for n in seen.values()) or manifest["sample_count"] != sum(seen.values()):
        raise ValueError("Camera sample index differs from manifest")
    if streaming:
        encoding = manifest["encoding"]
        counts = (manifest["captured_samples"], manifest["accepted_samples"],
                  encoding["received_samples"])
        if encoding["error"] or any(type(value) is not int or value != count for value in counts):
            raise ValueError("Capture and encoder sample counters differ")
        encoded = {view["name"]: view for view in encoding["views"]}
        if encoded.keys() != views.keys() or len(encoded) != len(encoding["views"]):
            raise ValueError("Encoder views differ from capture")
        for name, view in views.items():
            media = encoded[name]
            if (media["video"] != view["video"] or type(media["encoded_frames"]) is not int
                    or media["encoded_frames"] != count):
                raise ValueError("Encoder frame counts differ from capture")
            digest = hashlib.sha256()
            with (directory / view["video"]).open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != media["sha256"]:
                raise ValueError("Encoded video checksum mismatch")
    evidence = unpack((directory.parent.parent / "evidence.msgpack").read_bytes())
    terminal, spec = evidence["verdict"], evidence["specification"]
    if (terminal["episode_id"] != manifest["episode_id"]
            or spec["episode_id"] != manifest["episode_id"]
            or terminal.get("recording") != sealed or terminal["action_calls"] != count - 1
            or spec["snapshot_id"] != count or evidence.get("final_observation") is None
            or not math.isclose(terminal["native"]["simulation_time_s"], (count - 1) / fps,
                                rel_tol=0, abs_tol=1e-6)
            or spec["timing"]["control_frequency_hz"] != fps):
        raise ValueError("Recording differs from sealed owner terminal snapshot")
    return {"source_samples_complete": True, "source_sample_coverage": 1.0,
            "represented_samples": count, "terminal_frame_retained": True,
            "simulation_time_s": terminal["native"]["simulation_time_s"],
            "coverage_basis": "reset and every control-step snapshot, not every physics tick"}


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
            result["available"] = True
            terminal, spec = evidence["verdict"], evidence["specification"]
            if (not terminal.get("episode_id") or spec["episode_id"] != terminal["episode_id"]
                    or spec["task_id"] != evidence["config"]["id"]
                    or not terminal.get("native") or evidence.get("final_observation") is None
                    or not evidence.get("sources") or not evidence.get("events")
                    or evidence["events"][-1].get("verdict") != terminal):
                raise ValueError("Missing or mismatched terminal owner snapshot")
            return {"available": True, "complete": True,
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


def export_evidence(evidence, output, *, recording=False, required_views=(), timeout=300):
    """Bound optional artifact work after the verifier has saved its verdict.

    Called by the Linux verifier's main thread. A partial archive is retained
    on failure; only a fully closed archive receives the final filename.
    """
    evidence, output = Path(evidence), Path(output)
    result = {"recording": {"enabled": recording},
              "evidence": {"complete": False, "path": "evidence.tar.gz"}}

    def expired(*_):
        raise TimeoutError(f"Evidence export exceeded {timeout:g} seconds")

    compact = {}

    def include(member):
        parts = Path(member.name).parts
        omitted = {"cache", "data", "tmp"} | ({"recording"} if not recording else set())
        # Worker caches, application data and temporary links are not episode evidence.
        if member.issym() or (parts[:2] == ("episode", "evidence")
                             and len(parts) > 2 and parts[2] in omitted):
            return None
        if len(parts) >= 4 and parts[:3] == ("episode", "evidence", "recording"):
            allowed = compact.get(parts[3])
            if allowed is not None and (len(parts) > 5 or len(parts) == 5
                                        and (parts[4] not in allowed or not member.isfile())):
                return None
        return member

    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        result["terminal_evidence"] = terminal_evidence_status(evidence / "evidence", output)
        if recording:
            result["recording"]["complete"] = False
            for folder in (evidence / "evidence" / "recording").glob("*"):
                if not folder.is_dir() or folder.is_symlink():
                    continue
                metadata = []
                for filename in ("capture.json", "manifest.json"):
                    try:
                        value = read_json(folder / filename)
                        if isinstance(value, dict):
                            metadata.append(value)
                    except TimeoutError:
                        raise
                    except (OSError, ValueError):
                        pass
                if any(value.get("schema") == "robobridge/recording/4" for value in metadata):
                    names = {"capture.json", "manifest.json", "samples.jsonl", "encoder.log"}
                    for value in metadata:
                        views = value.get("views")
                        if not isinstance(views, list):
                            continue
                        for view in views:
                            if not isinstance(view, dict):
                                continue
                            name = view.get("name")
                            if isinstance(name, str) and name and Path(name).name == name:
                                names.add(f"{name}.mp4")
                                names.add(f"{name}.partial.mp4")
                    compact[folder.name] = names
        pending = output / "evidence.tar.gz.partial"
        with tarfile.open(pending, "w:gz", compresslevel=1) as archive:
            archive.add(evidence, arcname="episode", filter=include)
        pending.rename(output / "evidence.tar.gz")
        result["evidence"]["complete"] = True
        if recording:
            # Validate media last: its deadline must not prevent exporting owner evidence.
            try:
                result["recording"].update(recording_status(evidence / "evidence", required_views=required_views))
            except Exception as exc:
                result["recording"].update(complete=False, error=f"{type(exc).__name__}: {exc}")
    except Exception as exc:
        result["evidence"]["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    return result
