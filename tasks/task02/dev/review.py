"""Build a three-subtask/two-harness review from finalized owner evidence."""

import argparse
import csv
import hashlib
import html
import json
import shutil
import subprocess
import tarfile
from datetime import datetime, timezone
from pathlib import Path

import media


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".pending")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def copy(source, target):
    if not source.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("model.mjb", "states.f64", "__pycache__"))
    else:
        shutil.copy2(source, target)


def render(root, campaign, job, step, verdict):
    key = f"t{job['task_id']:02d}-{job['agent']}-{step.name}"
    folder = root / "review" / key
    receipt = folder / "media-check.json"
    if receipt.exists():
        return folder
    folder.mkdir(parents=True, exist_ok=True)
    owner = folder / "owner"
    if not owner.exists():
        with tarfile.open(step / "verifier/evidence.tar.gz") as archive:
            archive.extractall(owner, filter="data")
    recording = owner / "episode/evidence/recording"
    replay = folder / "replay"
    if not (replay / "replay.json").exists():
        subprocess.run(["docker", "run", "--rm", "--pull=never", "--network=none",
            "--gpus", f"device={campaign['render_gpu']}", "-v", f"{recording}:/recording:ro",
            "-v", f"{folder}:/output", "--entrypoint", "/opt/sim-env/bin/python",
            campaign["task_image"], "-m", "roboenv_runtime.adapters.libero.recording",
            "/recording", "/output/replay", "--size", "768"], check=True, timeout=3600)
    playback = media.read(replay / "replay.json", {})
    if not playback.get("passed"):
        raise ValueError("Native state playback did not pass")
    outcome = "SUCCESS" if verdict.get("success") else "UNSUCCESSFUL"
    info = media.edit(replay, folder / "edited.mp4",
        f"LIBERO Long task {job['task_id']} | {job['agent']} | seed {int(step.name[-2:]) - 1} | {outcome}\n"
        "GPT-6 Astra / low | Native 768px views | 4x simulation speed")
    media.camera_alignment(recording, replay, folder / "camera-alignment.json")
    write(receipt, info)
    return folder


def build(root, *, render_videos=False):
    root = Path(root).resolve()
    campaign = media.read(root / "campaign.json")
    output = root / "web"
    output.mkdir(exist_ok=True)
    rows = []
    for job in campaign["jobs"]:
        trials = sorted((root / "jobs" / job["name"]).glob("*/trial.log"))
        if len(trials) > 1:
            raise ValueError("Unexpected duplicate trial; automatic retries are forbidden")
        trial = trials[0].parent if trials else None
        result = media.read(trial / "result.json", {}) if trial else {}
        step_results = {s["step_name"]: s for s in result.get("step_results", [])}
        previous = {}
        for index, seed in enumerate(campaign["seeds"], 1):
            name = f"episode_{index:02d}"
            key = f"t{job['task_id']:02d}-{job['agent']}-{name}"
            row = {"id": key, "task_id": job["task_id"], "task": job["instruction"],
                   "harness": job["agent"], "seed": seed, "episode": name,
                   "status": "pending", "verdict": None, "links": {}, "errors": []}
            execution = step_results.get(name, {})
            exception = execution.get("exception_info")
            row["execution"] = {"status": "interrupted" if exception else
                                "finished" if (execution.get("agent_execution") or {}).get("finished_at") else "pending",
                                "exception": exception, "timing": execution.get("agent_execution")}
            if exception:
                row["process_exception"] = exception["exception_message"]
                log = media.read(trial / "steps" / name / "agent/effective-model.json", {})
                row["execution"]["model_config"] = log
                console = trial / "steps" / name / "agent/kinex.log"
                if console.exists() and "usage_limit_reached" in console.read_text():
                    row["execution"]["reason"] = "usage_limit_reached"
            if trial and (trial / "exception.txt").exists():
                row["process_exception"] = (trial / "exception.txt").read_text(errors="replace")[-2000:]
            step = trial / "steps" / name if trial else None
            verdict = media.read(step / "verifier/episode.json") if step else None
            if verdict is None:
                if job["status"] in {"process_finished", "process_failed"}:
                    row["status"] = "not_run_or_missing_evidence"
                elif job["status"] == "running":
                    row["status"] = "queued_or_running"
                rows.append(row)
                continue
            row.update(status="complete", verdict=verdict)
            prefix = f"episodes/t{job['task_id']:02d}/{job['agent']}/{name}"
            folder = output / prefix
            folder.mkdir(parents=True, exist_ok=True)
            # Verifier writes episode.json after sealing its evidence archive. Agent
            # collection may finish later, so refresh the small artifacts on each scan.
            for n in ("episode.json", "artifacts.json", "reward.json", "workspace.json", "workspace.tar.gz"):
                copy(step / "verifier" / n, folder / "verifier" / n)
            copy(step / "agent", folder / "agent")
            copy(root / "interaction-assets" / job["name"] / name, folder / "interaction-assets")
            (folder / "session.txt").write_text(media.transcript(folder / "agent"))
            previous, previews = media.learned_versions(folder / "verifier/workspace.tar.gz", folder, previous)
            native = root / "review" / key
            if render_videos and media.read(step / "verifier/artifacts.json", {}).get("recording", {}).get("complete"):
                try:
                    native = render(root, campaign, job, step, verdict)
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    row["errors"].append(f"Media: {type(exc).__name__}: {exc}")
            row["media"] = media.read(native / "media-check.json")
            if media.read(native / "render-error.json"):
                row["errors"].append("HD rendering requires inspection")
            if row["media"]:
                for n in ("edited.mp4", "edited.frames.json", "camera-alignment.json", "media-check.json"):
                    if not (folder / n).exists():
                        copy(native / n, folder / n)
                copy(native / "replay/replay.json", folder / "replay.json")
                row["links"]["video"] = prefix + "/edited.mp4"
                row["links"]["replay"] = prefix + "/replay.json"
            else:
                row["errors"].append("Edited video pending")
            for n in ("result.json", "evidence/terminal.json", "evidence/recording/manifest.json",
                      "evidence/recording/commands.jsonl", "evidence/recording/timeline.jsonl"):
                copy(native / "owner/episode" / n, folder / "owner" / n)
            index_data = media.read(folder / "interaction-assets/index.json", {"files": {}})
            gallery = ('<!doctype html><meta charset="utf-8"><title>Interaction images</title>'
                       '<h1>Captured interaction images</h1><p>Presence alone does not prove use. '
                       'Match source paths against session attachments; temporary files can persist across episodes.</p>')
            for entry in index_data["files"].values():
                gallery += (f'<p>{html.escape(entry["source"])}</p>'
                            f'<img loading="lazy" style="max-width:90vw" src="interaction-assets/{entry["file"]}">')
            (folder / "images.html").write_text(gallery)
            row["links"].update(session=prefix + "/session.txt", verdict=prefix + "/verifier/episode.json",
                workspace=prefix + "/verifier/workspace.tar.gz", diff=prefix + "/workspace-diff.txt",
                images=prefix + "/images.html")
            row["resources"] = [{"name": p["name"], "file": prefix + "/" + p["file"]} for p in previews]
            row["links"]["raw_sessions"] = [p.relative_to(output).as_posix() for p in (folder / "agent").rglob("*.jsonl")]
            if (folder / "agent/trace.json").exists():
                row["links"]["raw_sessions"].append(prefix + "/agent/trace.json")
            if not verdict.get("valid"):
                row["errors"].append("Native evidence invalid")
            if (folder / "session.txt").read_text() == "Session missing":
                row["errors"].append("Session missing")
            rows.append(row)
    data = {"schema": "rlebench/task02-review/1", "updated_at": datetime.now(timezone.utc).isoformat(),
            "model": campaign["model"], "effort": "low", "kinex_version": "0.4.0",
            "max_steps": 5000, "timeout_seconds": 28800, "seeds": campaign["seeds"],
            "campaign_status": campaign["status"], "episodes": rows,
            "complete": len(rows) == 18 and all(r["status"] == "complete" and not r["errors"] for r in rows)}
    write(output / "data.json", data)
    shutil.copy2(Path(__file__).with_name("review.html"), output / "index.html")
    with (output / "episodes.csv").open("w") as stream:
        writer = csv.writer(stream)
        writer.writerow(["task_id", "agent", "seed", "status", "valid", "native_success", "native_steps", "termination",
                         "execution_status", "execution_reason"])
        for r in rows:
            v = r["verdict"] or {}
            writer.writerow([r["task_id"], r["harness"], r["seed"], r["status"], v.get("valid"),
                             v.get("success"), v.get("steps"), v.get("reason"),
                             r["execution"]["status"], r["execution"].get("reason")])
    # Web output is a separate lightweight tree. Raw recordings remain private.
    forbidden = [p for p in output.rglob("*") if p.is_file() and p.name in {"model.mjb", "states.f64", "evidence.tar.gz"}]
    if forbidden:
        raise ValueError("Heavy native evidence entered the website")
    if data["complete"]:
        write(output / "manifest.json", {p.relative_to(output).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in output.rglob("*") if p.is_file() and p.name != "manifest.json"})
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("--render", action="store_true")
    args = parser.parse_args()
    result = build(args.campaign, render_videos=args.render)
    print(json.dumps({"episodes": len(result["episodes"]), "complete": result["complete"]}))
