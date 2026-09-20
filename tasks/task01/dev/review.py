"""Build an evidence-linked episode review, including actual native HD video edits."""

import argparse
import difflib
import hashlib
import json
import math
import shutil
import subprocess
import tarfile
from pathlib import Path


def read(path, default=None):
    return json.loads(path.read_text()) if path.is_file() else default


def run(command):
    subprocess.run([str(x) for x in command], check=True)


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def decode(path):
    run(["ffmpeg", "-v", "error", "-xerror", "-i", path, "-f", "null", "-"])
    return json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=width,height,nb_frames:format=duration", "-of", "json", str(path)], text=True))


def edit(replay, output, title):
    title_path = output.with_suffix(".txt")
    title_path.write_text(title)
    # The title is data in a file, never executable shell/filter text.
    filters = ("[0:v][1:v]hstack=inputs=2,pad=iw:ih+128:0:128:color=0x101827,"
               "drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf:"
               f"textfile='{title_path}':expansion=none:fontsize=25:fontcolor=white:x=28:y=22,"
               "setpts=PTS/4,tpad=start_duration=1:start_mode=clone:stop_duration=2:stop_mode=clone[v]")
    run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", replay / "camera_0.mp4",
         "-i", replay / "camera_1.mp4", "-filter_complex", filters, "-map", "[v]",
         "-an", "-r", "20", "-c:v", "libx264", "-threads", "4", "-preset", "fast",
         "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", output])
    source_frames = read(replay / "frames.json", [])
    mapping = {"speed": 4, "title_hold_seconds": 1, "final_hold_seconds": 2,
               "waiting_policy": "Synchronous model waiting omitted; all native states retained in HD sources",
               "frames": [{**frame, "edited_seconds": 1 + i / 80}
                          for i, frame in enumerate(source_frames)]}
    output.with_suffix(".frames.json").write_text(json.dumps(mapping))
    return decode(output)


def camera_alignment(recording, replay, output):
    """Sample image alignment; HD is reduced only for comparison, never for delivery."""
    manifest = read(recording / "manifest.json")
    frames = read(recording / "video-frames.json")
    height, width = manifest["camera_size"]
    chosen = sorted({0, len(frames) // 2, len(frames) - 1})

    def pixels(path, indices):
        selection = "+".join(f"eq(n,{index})" for index in indices)
        value = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror",
            "-i", str(path), "-vf", f"select='{selection}',scale={width}:{height}:flags=area",
            "-vsync", "0", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])
        count = width * height * 3
        if len(value) != len(indices) * count:
            raise ValueError("Camera alignment samples are missing")
        return [value[i * count:(i + 1) * count] for i in range(len(indices))]

    samples = []
    for camera in range(len(manifest["cameras"])):
        original = pixels(recording / f"camera_{camera}.mp4", chosen)
        rendered = pixels(replay / f"camera_{camera}.mp4", [frames[i]["index"] for i in chosen])
        for index, (first, second) in enumerate(zip(original, rendered, strict=True)):
            delta = [abs(a - b) for a, b in zip(first, second, strict=True)]
            mse = sum(d * d for d in delta) / len(delta)
            samples.append({"camera": camera, "control_frame": frames[chosen[index]]["frame"],
                "mean_absolute_pixel_error": sum(delta) / len(delta),
                "psnr_db": 10 * math.log10(255 ** 2 / mse) if mse else None})
    receipt = {"method": "HD downsampled to original dimensions for sampled visual QA",
               "minimum_psnr_db": 25, "samples": samples,
               "passed": all(s["psnr_db"] is None or s["psnr_db"] >= 25 for s in samples)}
    output.write_text(json.dumps(receipt, indent=2))
    if not receipt["passed"]:
        raise ValueError("Sampled raw/HD camera alignment requires inspection")
    return receipt


def transcript(agent):
    trace = read(agent / "trace.json")
    if trace:
        lines = []
        for message in trace.get("messages", []):
            lines.append(f"\n--- {message.get('role', 'message')} ---")
            for part in message.get("parts", []):
                if part.get("text"):
                    lines.append(part["text"])
                if part.get("type") == "tool":
                    lines.append(json.dumps(part, ensure_ascii=False))
        return "\n".join(lines)
    native = sorted((agent / "sessions").rglob("*.jsonl")) if (agent / "sessions").exists() else []
    if native:
        lines = []
        for path in native:
            for line in path.read_text().splitlines():
                event = json.loads(line)
                payload = event.get("payload", {})
                if event.get("type") == "turn_context":
                    lines.append(f"\n[Turn: {payload.get('model')} / {payload.get('effort')}]")
                if event.get("type") == "compacted":
                    lines.append("\n[Compaction]\n" + payload.get("message", ""))
                if event.get("type") != "response_item":
                    continue
                lines.append(f"\n--- {event.get('timestamp', '')} "
                             f"{payload.get('role', payload.get('type', 'event'))} ---")
                if payload.get("type") == "message":
                    lines.extend(part.get("text", "[Image]") for part in payload.get("content", []))
                else:
                    lines.append(json.dumps(payload, ensure_ascii=False, indent=2))
        return "\n".join(lines)
    return (agent / "codex.txt").read_text() if (agent / "codex.txt").exists() else "Session missing"


def learned_versions(archive, folder, previous):
    """Compare archived resource versions without executing agent-authored files."""
    roots = ("tools/", "skills/", "memos/", ".kinex/tool/", ".kinex/skill/", ".kinex/memos/")
    current, previews, changes = {}, [], []
    if archive.is_file():
        with tarfile.open(archive) as bundle:
            for member in bundle.getmembers():
                if not member.isfile() or not member.name.startswith(roots):
                    continue
                if member.size > 2 * 1024 * 1024:
                    current[member.name] = "[Large resource: full bytes retained in workspace archive]\n"
                    continue
                raw = bundle.extractfile(member).read()
                current[member.name] = (raw.decode("utf-8", errors="replace") if b"\x00" not in raw
                                        else "[Binary resource: retained in workspace archive]\n")
    for index, (name, content) in enumerate(sorted(current.items())):
        path = folder / f"resource-{index:03d}.txt"
        path.write_text(content)
        previews.append({"name": name, "file": path.name})
    for name in sorted(previous.keys() | current.keys()):
        if previous.get(name) == current.get(name):
            continue
        changes.extend(difflib.unified_diff(previous.get(name, "").splitlines(keepends=True),
                       current.get(name, "").splitlines(keepends=True),
                       fromfile="previous/" + name, tofile="current/" + name))
    (folder / "workspace-diff.txt").write_text("".join(changes) or "No learned resource changes.\n")
    return current, previews


def build(jobs, output, image, gpu, include_jobs=None):
    jobs, output = Path(jobs).resolve(), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    for result_path in sorted(jobs.rglob("result.json")):
        if include_jobs and result_path.relative_to(jobs).parts[0] not in include_jobs:
            continue
        result = read(result_path, {})
        if "trial_name" not in result:
            continue
        trial = result_path.parent
        agent_info = result.get("agent_info") or {}
        harness = agent_info.get("name", "unknown")
        previous_resources = {}
        for step in result.get("step_results") or []:
            name = step["step_name"]
            key = hashlib.sha256(str(trial.relative_to(jobs)).encode()).hexdigest()[:10] + "-" + name
            source = trial / "steps" / name
            folder = output / "episodes" / key
            folder.mkdir(parents=True, exist_ok=True)
            for directory in ("agent", "verifier", "artifacts"):
                if (source / directory).exists():
                    shutil.copytree(source / directory, folder / directory, dirs_exist_ok=True)
            verdict = read(folder / "verifier/episode.json", {})
            artifact_status = read(folder / "verifier/artifacts.json", {})
            archive = folder / "verifier/evidence.tar.gz"
            extracted = folder / "owner"
            errors = []
            if archive.is_file() and not extracted.exists():
                with tarfile.open(archive) as bundle:
                    bundle.extractall(extracted, filter="data")
            recording = extracted / "episode/evidence/recording"
            replay = folder / "replay"
            edited = folder / "edited.mp4"
            media = None
            if recording.is_dir():
                try:
                    if not replay.exists():
                        run(["docker", "run", "--rm", "--pull=never", "--network=none",
                             "--gpus", f"device={gpu}", "-v", f"{recording}:/recording:ro",
                             "-v", f"{folder}:/output", "--entrypoint", "/opt/sim-env/bin/python",
                             image, "-m", "roboenv_runtime.adapters.robocasa.recording",
                             "/recording", "/output/replay", "--size", "768"])
                    receipt = read(replay / "replay.json", {})
                    if not receipt.get("passed"):
                        raise ValueError("HD native playback did not pass")
                    if not edited.exists():
                        outcome = "SUCCESS" if verdict.get("success") else "UNSUCCESSFUL"
                        media = edit(replay, edited,
                            f"OpenFridge  |  {harness}  |  {name}  |  {outcome}\n"
                            "GPT-6 Astra / low  |  Native 768px cameras  |  4x simulation speed")
                    else:
                        media = decode(edited)
                    for video in recording.glob("*.mp4"):
                        decode(video)
                    for video in replay.glob("*.mp4"):
                        decode(video)
                    camera_alignment(recording, replay, folder / "camera-alignment.json")
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    errors.append(f"Media: {type(exc).__name__}: {exc}")
            else:
                errors.append("Owner recording missing")
            session = transcript(folder / "agent")
            (folder / "session.txt").write_text(session)
            if session == "Session missing":
                errors.append("Session missing")
            resource = read(folder / "verifier/workspace.json", {})
            previous_resources, resource_files = learned_versions(
                folder / "verifier/workspace.tar.gz", folder, previous_resources)
            if not artifact_status.get("workspace_complete"):
                errors.append("Workspace snapshot incomplete")
            if not artifact_status.get("recording", {}).get("complete"):
                errors.append("Owner recording incomplete")
            if not verdict.get("valid"):
                errors.append("Native evidence invalid")
            prefix = folder.relative_to(output).as_posix()
            log = folder / "agent/kinex.log"
            model_limit = (log.is_file() and "Model loop reached its 100-step limit" in log.read_text())
            rows.append({"id": key, "harness": harness, "task": result.get("task_name"),
                "episode": name, "verdict": verdict, "exception": step.get("exception_info"),
                "termination": "100 model-turn limit" if model_limit else verdict.get("reason"),
                "usage": step.get("agent_result"), "timing": step.get("agent_execution"),
                "resources": resource, "artifacts": artifact_status,
                "resource_files": [{"name": item["name"], "file": f"{prefix}/{item['file']}"}
                                   for item in resource_files],
                "media": media, "replay": read(replay / "replay.json"), "errors": errors,
                "camera_alignment": read(folder / "camera-alignment.json"),
                "links": {"video": f"{prefix}/edited.mp4" if media else None,
                          "session": f"{prefix}/session.txt", "verdict": f"{prefix}/verifier/episode.json",
                          "evidence": f"{prefix}/verifier/evidence.tar.gz",
                          "workspace": f"{prefix}/verifier/workspace.tar.gz",
                          "workspace_manifest": f"{prefix}/verifier/workspace.json",
                          "workspace_diff": f"{prefix}/workspace-diff.txt",
                          "agent_log": (f"{prefix}/agent/kinex.log" if log.is_file()
                                        else f"{prefix}/agent/codex.txt"),
                          "raw_sessions": [p.relative_to(output).as_posix()
                                           for p in sorted((folder / "agent").rglob("*"))
                                           if p.is_file() and p.suffix == ".jsonl"]
                                          + ([f"{prefix}/agent/trace.json"]
                                             if (folder / "agent/trace.json").is_file() else []),
                          "frames": f"{prefix}/edited.frames.json",
                          "hd": [f"{prefix}/replay/camera_{i}.mp4" for i in range(2)],
                          "raw": [f"{prefix}/owner/episode/evidence/recording/camera_{i}.mp4" for i in range(2)]}})
    data = {"schema": "rlebench/task01-review/1", "model": "openai/gpt-6-astra",
            "effort": "low", "service_tier": "default", "episodes": rows,
            "included_jobs": include_jobs,
            "execution_valid": bool(rows) and all(r["verdict"].get("valid")
                                                    and not r["exception"] for r in rows),
            "complete": all(sum(r["harness"] == h for r in rows) == 5 for h in ("kinex", "codex"))
                        and len(rows) == 10 and all(not r["errors"] for r in rows)}
    (output / "data.json").write_text(json.dumps(data, indent=2))
    shutil.copy2(Path(__file__).with_name("review.html"), output / "index.html")
    manifest = {p.relative_to(output).as_posix(): digest(p) for p in output.rglob("*")
                if p.is_file() and p != output / "manifest.json"}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps({"site": str(output), "episodes": len(rows), "complete": data["complete"]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--gpu", default="2")
    parser.add_argument("--include-jobs", nargs="+", help="Explicit formal jobs; preserve setup failures separately")
    args = parser.parse_args()
    build(args.jobs, args.out, args.image, args.gpu, args.include_jobs)
