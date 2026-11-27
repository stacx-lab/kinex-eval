"""Validate kinex-sim's finalized spectator products separately from native scores."""

import json
import math
import subprocess
from fractions import Fraction
from pathlib import Path

from kinex_eval.io import read_json


def recording_status(directory, *, required_views=()):
    directory = Path(directory)
    result = {"complete": False, "video_available": False, "videos": []}
    try:
        manifest = read_json(directory / "recording.json")
        if manifest.get("schema") not in {"kinex-sim/recording/1", "rosbridge/recording/1"}:
            raise ValueError("Unknown kinex-sim recording schema")
        result["manifest"] = manifest
        views = manifest.get("views", {})
        if not views or set(required_views) - views.keys():
            raise ValueError("Missing kinex-sim recording views")
        for view in views.values():
            if view.get("error") or view.get("received", 0) < 1 or not view.get("segments"):
                raise ValueError("Incomplete kinex-sim spectator stream")
            for segment in view["segments"]:
                name = Path(segment["file"])
                path = directory / name
                if (name.name != str(name) or name.suffix != ".mp4" or path.is_symlink()
                        or not path.is_file() or path.stat().st_size == 0
                        or type(segment.get("frames")) is not int or segment["frames"] < 1):
                    raise ValueError("Missing or invalid kinex-sim video segment")
                probe = subprocess.run([
                    "ffprobe", "-v", "error", "-threads", "1", "-count_frames",
                    "-select_streams", "v:0", "-show_streams", "-of", "json", str(path),
                ], capture_output=True, text=True, timeout=60, check=True)
                stream, = json.loads(probe.stdout)["streams"]
                if (probe.stderr.strip() or int(stream["nb_read_frames"]) != segment["frames"]
                        or stream["width"] != segment["width"] + segment["width"] % 2
                        or stream["height"] != segment["height"] + segment["height"] % 2
                        or not math.isclose(float(Fraction(stream["avg_frame_rate"])),
                                            segment["fps"], abs_tol=1e-6)):
                    raise ValueError("kinex-sim video differs from its encoder journal")
                result["videos"].append({"path": f"recording/{name}", "frames": segment["frames"],
                                         "fps": segment["fps"], "channel": "spectator",
                                         "bytes": path.stat().st_size})
        result["video_available"] = True
        if manifest.get("state") != "complete" or manifest.get("error"):
            raise ValueError("kinex-sim recording did not finalize cleanly")
        result.update(complete=True, lossless=False,
                      encoder_queue_drops=sum(v.get("dropped", 0) for v in views.values()))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result
