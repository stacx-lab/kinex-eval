"""Build an evidence-linked episode review, with native HD video edits."""

import difflib
import hashlib
import json
import math
import subprocess
import tarfile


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
