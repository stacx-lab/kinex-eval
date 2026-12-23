"""Root verifier: trust only the simulation owner's retained evidence."""

import argparse
import json
import os
import shutil
import signal
import socket
from pathlib import Path

from kinex_eval.io import read_json, write_json
from kinex_eval.recording import export_evidence, snapshot
from kinex_eval.usage import load_usage, require_complete_usage
from kinex_eval.workspace import shipped_files

from . import handson
from .feedback import publish_previous_result, reset_generated_workspace
from .sim_runtime import validate_episode


def owner_command(root, op, episode, timeout=1200):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(timeout)
        connection.connect(str(Path(root) / "private/control.sock"))
        connection.sendall(json.dumps({"op": op, "episode": episode}).encode() + b"\n")
        with connection.makefile("rb") as stream:
            response = json.loads(stream.readline(4 * 1024 * 1024))
    if response.get("ok") is not True:
        raise RuntimeError(response.get("error", "Missing owner response"))
    return response["result"]


def stop_agent_processes(uid=1000):
    """A shared container must not carry background controllers into the next world."""
    for directory in Path("/proc").iterdir():
        if not directory.name.isdigit():
            continue
        try:
            if directory.stat().st_uid == uid:
                os.kill(int(directory.name), signal.SIGKILL)
        except (FileNotFoundError, ProcessLookupError):
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("episode", type=int)
    parser.add_argument("--config", type=Path, default=Path("/tests/protocol.json"))
    parser.add_argument("--root", type=Path, default=Path("/run/kinex-eval"))
    parser.add_argument("--out", type=Path, default=Path("/logs/verifier"))
    parser.add_argument("--require-complete-usage", action="store_true")
    parser.add_argument("--agent-logs", type=Path, default=Path("/logs/agent"))
    parser.add_argument("--usage-pause-file", type=Path)
    args = parser.parse_args()
    settings = read_json(args.config)
    version = settings.get("version", "episodic-learning-v1")
    feedback = settings.get("previous_episode_feedback", False)
    retention = settings.get("memory_retention", "retain")
    if (version not in {"episodic-learning-v1", "episodic-learning-v2", "robodojo-v1",
                        "independent-evaluation-v1", handson.PROTOCOL}
            or type(feedback) is not bool or retention not in {"retain", "reset"}
            or version in {"independent-evaluation-v1", handson.PROTOCOL} and (
                feedback or retention != "reset" or settings["episodes"] != 1)
            or version == "episodic-learning-v1" and (feedback or retention != "retain")):
        raise ValueError("Invalid versioned episode learning policy")
    stop_agent_processes()
    args.out.mkdir(parents=True, exist_ok=True)
    args.out.chmod(0o700)
    # Harbor archives this bind mount before the next agent starts. Remove
    # agent-created paths after stopping its processes; never follow its links.
    for entry in args.out.iterdir():
        if entry.is_symlink() or not entry.is_dir():
            entry.unlink()
        else:
            shutil.rmtree(entry)
    report = {"episode": args.episode, "planned_episodes": settings["episodes"], "valid": False}
    effective = args.root / "private/sim.json"
    if effective.is_file():  # the run's --sim options, as the owner applied them at launch
        settings = {**settings, "sim": read_json(effective)["options"],
                    "episode_specs": read_json(effective)["episodes"]}
    spec = settings["episode_specs"][args.episode - 1]
    if version == handson.PROTOCOL:
        settings["seeds"] = [spec["seed"]]
    if version in {"independent-evaluation-v1", handson.PROTOCOL}:
        report.update(protocol=version, task_id=spec["task"]["id"], seed=spec["seed"])
    write_json(args.out / "protocol.json", settings)
    artifacts = {"schema": "kinex-eval/episode-artifacts/1", "workspace_complete": False}
    evidence = args.root / "private" / f"episode_{args.episode:02d}"
    recording = settings.get("recording", False)
    try:
        # Finishing a held episode first runs it on to its step limit, within Harbor's longer verifier budget.
        timeout = 3300 if spec.get("hold_to_step_limit") else 1200
        record = owner_command(args.root, "finish", args.episode, 10200 if version == handson.PROTOCOL else timeout)
        result = validate_episode(record, spec=spec, journal=evidence / "evidence/episode-results.jsonl")
        if "instruction_templates" in spec:
            # The run chose the reviewed goal or the native instruction; its result names which.
            if record.get("instructions") not in spec["instruction_templates"]:
                raise ValueError("The owner did not record the run's instructions")
            result["instructions"] = record["instructions"]
        report.update(result, valid=True)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    try:
        # The owner's export for this episode is what it shipped; the workspace itself is agent-writable.
        export = args.root / "public" / f"episode_{args.episode:02d}"
        shipped = shipped_files(export) if export.is_dir() else None
        snapshot("/workspace", args.out, args.root / "private/workspace-previous.json", shipped=shipped)
        artifacts["workspace_complete"] = True
    except (OSError, ValueError) as exc:
        artifacts["workspace_error"] = f"{type(exc).__name__}: {exc}"
    ledger = args.root / "private/verified.json"
    records = read_json(ledger) if ledger.exists() else []
    if len(records) != args.episode - 1:
        raise ValueError("Verifier episode order mismatch")
    if report["valid"] and "effective_layout" in (report.get("initialization") or {}):
        layouts = [(r.get("native_task"), r.get("initialization", {}).get("effective_layout")) for r in records]
        if (report.get("native_task"), report["initialization"]["effective_layout"]) in layouts:
            report.update(valid=False, error="Native saved layout repeated across episodes")
    records.append(report)
    transition_valid = True
    if args.require_complete_usage:
        try:
            usage = load_usage(args.agent_logs)
            write_json(args.out / "usage.json", usage)
            require_complete_usage(usage)
            report["usage_complete"] = True
        except (OSError, ValueError, RuntimeError) as exc:
            transition_valid = False
            report.update(usage_complete=False, usage_error=f"{type(exc).__name__}: {exc}")
            if args.usage_pause_file:
                args.usage_pause_file.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with args.usage_pause_file.open("x") as stream:
                        json.dump({"task": spec["task"]["id"], "episode": args.episode,
                                   "error": report["usage_error"]}, stream)
                except FileExistsError:
                    pass
    if args.usage_pause_file and args.usage_pause_file.exists():
        transition_valid = False
        report["campaign_paused"] = True
    if report["valid"] and transition_valid and args.episode < settings["episodes"]:
        try:
            if retention == "reset":
                reset_generated_workspace("/workspace", "/etc/kinex-eval/generated-workspace.json",
                                          args.out / "workspace-full.tar.gz")
            owner_command(args.root, "advance", args.episode)
            if feedback:
                publish_previous_result(args.root, report)
        except (OSError, ValueError, RuntimeError) as exc:
            transition_valid = False
            report["transition_error"] = f"{type(exc).__name__}: {exc}"
    if version in {"episodic-learning-v2", "robodojo-v1"} or not transition_valid:
        report["transition_valid"] = transition_valid
    write_json(ledger, records)
    write_json(args.out / "episode.json", report)
    write_json(args.out / "episodes.json", records)
    write_json(args.out / "reward.json", {
        "reward": sum(r.get("success", False) and r["valid"] for r in records) / settings["episodes"],
        "valid": float(all(r["valid"] and r.get("transition_valid", True) for r in records)),
    })
    # Native scores survive an export error or an external verifier timeout.
    artifacts.update(recording={"enabled": recording}, evidence={"complete": False})
    write_json(args.out / "artifacts.json", artifacts)
    artifacts.update(export_evidence(evidence, args.out, recording=recording,
                                    required_views=settings.get("required_recording_views", [])))
    write_json(args.out / "artifacts.json", artifacts)
    # Invalid evidence must abort later steps; min_reward gates the valid metric.
    return 0 if report["valid"] and transition_valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
