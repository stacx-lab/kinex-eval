"""Root verifier: trust only the simulation owner's retained evidence."""

import argparse
import json
import math
import os
import shutil
import signal
import socket
from pathlib import Path

from rlebench2.io import read_json, write_json
from rlebench2.recording import export_evidence, snapshot
from rlebench2.usage import load_usage, require_complete_usage

from .backends import BACKENDS
from .evidence import validate_initialization, validate_libero_initialization
from .feedback import publish_previous_result, reset_generated_workspace


def owner_command(root, op, episode):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(1200)
        connection.connect(str(Path(root) / "private/control.sock"))
        connection.sendall(json.dumps({"op": op, "episode": episode}).encode() + b"\n")
        with connection.makefile("rb") as stream:
            response = json.loads(stream.readline(4 * 1024 * 1024))
    if response.get("ok") is not True:
        raise RuntimeError(response.get("error", "Missing owner response"))
    return response["result"]


def validate_episode(record, *, spec, journal, observation=None, initial_observation=None):
    if spec.get("provider") == "rosbridge":
        from .ros_runtime import validate_episode as validate_ros

        return validate_ros(record, spec=spec, journal=journal)
    if spec.get("provider") == "robobridge":
        from .bridge_runtime import validate_episode as validate_bridge

        return validate_bridge(record, spec=spec, journal=journal)
    seed, max_steps = spec["seed"], spec["max_steps"]
    backend = spec["task"]["id"].split("/", 1)[0]
    native_record = BACKENDS[backend].evidence != "mujoco"
    initialization = None
    if native_record:
        captured = observation if observation is not None else initial_observation
        if backend == "simple" and initial_observation is not None:
            captured = initial_observation
        initialization = validate_initialization(captured, spec)
    elif backend == "libero":
        initialization = validate_libero_initialization(record.get("initialization", {}), spec)
    if record.get("valid") is not True or record.get("seed") != seed:
        raise ValueError("Missing or mismatched owner evidence")
    terminal = record["terminal"]
    status, verdict = terminal["status"], terminal["verdict"]
    if (status.get("schema") != "roboenv/simulation-status/1"
            or status.get("session") != record["session"] or status.get("generation") != 0
            or status.get("terminal") is not True or verdict.get("submitted") is not True
            or terminal.get("seed") != seed):
        raise ValueError("Terminal identity or submission is invalid")
    budget = status["budget"]
    if (type(budget.get("used")) is not int or budget["used"] < 0
            or max_steps is not None and budget["used"] > max_steps
            or budget.get("max") != max_steps or budget != verdict["budget"]
            or native_record and budget.get("unit") != "action_frames"):
        raise ValueError("Final step accounting is invalid")
    if backend == "libero" and budget["used"] < initialization["initialization_frames"]:
        raise ValueError("Native step accounting omits initialization frames")
    success = status["success"]
    reward = verdict.get("reward")
    if (type(success) is not bool or success != verdict.get("completed")
            or type(reward) not in (int, float) or not math.isfinite(reward)
            or not 0 <= reward <= 1 or not native_record and reward != float(success)):
        raise ValueError("Success and native verdict disagree")
    if native_record and (terminal.get("task") != spec["task"]["id"]
            or record.get("initialization") != initialization):
        raise ValueError("Success and native verdict disagree")
    if native_record and observation is not None:
        observed_success = observation.get("native_success")
        if (observed_success != success or observation.get("budget") != budget
                or observation.get("submitted") is not True):
            raise ValueError("Success and native verdict disagree")
    reasons = {"success", "step_limit", "stopped"} | ({"native_done"} if native_record else set())
    if status["reason"] not in reasons:
        raise ValueError("Unknown termination reason")
    if (status["reason"] == "success") != success:
        raise ValueError("Success and termination reason disagree")
    if status["reason"] == "step_limit" and (max_steps is None or budget["used"] != max_steps):
        raise ValueError("Step-limit termination is premature")
    raw = Path(journal).read_bytes()
    if not raw or not raw.endswith(b"\n"):
        raise ValueError("Missing or truncated owner journal")
    pending, finished = {}, set()
    for line in raw.splitlines():
        event = json.loads(line)
        request = event["request"]
        identifier = request["request_id"]
        if request["session"] != record["session"] or request["generation"] != 0:
            raise ValueError("Journal crosses episode identities")
        if request["op"] in {"reset", "reset_same_task", "restore", "checkpoint", "exec", "skill", "vla"}:
            raise ValueError("Unexpected owner operation")
        if event["phase"] == "intent":
            if identifier in pending or identifier in finished:
                raise ValueError("Duplicate journal request")
            pending[identifier] = request
            continue
        if event["phase"] not in {"commit", "error"} or pending.pop(identifier, None) != request:
            raise ValueError("Unmatched journal response")
        finished.add(identifier)
    if pending:
        raise ValueError("Journal contains unresolved operations")
    return {"success": success, "native_reward": reward, "initialization": initialization,
            "reason": status["reason"], "steps": budget["used"],
            "step_limit": max_steps, "simulation_time_s": status.get("simulation_time_s")}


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
    parser.add_argument("--root", type=Path, default=Path("/run/rlebench"))
    parser.add_argument("--out", type=Path, default=Path("/logs/verifier"))
    parser.add_argument("--require-complete-usage", action="store_true")
    parser.add_argument("--agent-logs", type=Path, default=Path("/logs/agent"))
    parser.add_argument("--usage-pause-file", type=Path)
    args = parser.parse_args()
    settings = read_json(args.config)
    version = settings.get("version", "episodic-learning-v1")
    feedback = settings.get("previous_episode_feedback", False)
    retention = settings.get("memory_retention", "retain")
    if (version not in {"episodic-learning-v1", "episodic-learning-v2"}
            or type(feedback) is not bool or retention not in {"retain", "reset"}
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
    spec = settings["episode_specs"][args.episode - 1]
    write_json(args.out / "protocol.json", settings)
    artifacts = {"schema": "rlebench/episode-artifacts/1", "workspace_complete": False}
    evidence = args.root / "private" / f"episode_{args.episode:02d}"
    recording = settings.get("recording", False)
    try:
        snapshot("/workspace", args.out, args.root / "private/workspace-previous.json")
        artifacts["workspace_complete"] = True
    except (OSError, ValueError) as exc:
        artifacts["workspace_error"] = f"{type(exc).__name__}: {exc}"
    try:
        record = owner_command(args.root, "finish", args.episode)
        observation = initial_observation = None
        bridge = spec.get("provider") == "robobridge"
        ros = spec.get("provider") == "rosbridge"
        if not (bridge or ros) and BACKENDS[spec["task"]["id"].split("/", 1)[0]].evidence != "mujoco":
            initial_observation = read_json(evidence / "evidence/native-initialization.json")
        report.update(validate_episode(
            record, spec=spec,
            journal=evidence / ("evidence/episode-results.jsonl" if ros else
                                "evidence/journal.msgpack" if bridge else "evidence/journal/actions.jsonl"), observation=observation,
            initial_observation=initial_observation,
        ), valid=True)
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    ledger = args.root / "private/verified.json"
    records = read_json(ledger) if ledger.exists() else []
    if len(records) != args.episode - 1:
        raise ValueError("Verifier episode order mismatch")
    if report["valid"] and "effective_layout" in (report.get("initialization") or {}):
        layouts = [r.get("initialization", {}).get("effective_layout") for r in records]
        if report["initialization"]["effective_layout"] in layouts:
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
                reset_generated_workspace("/workspace", "/etc/rlebench/generated-workspace.json",
                                          args.out / "workspace-full.tar.gz")
            owner_command(args.root, "advance", args.episode)
            if feedback:
                publish_previous_result(args.root, report)
        except (OSError, ValueError, RuntimeError) as exc:
            transition_valid = False
            report["transition_error"] = f"{type(exc).__name__}: {exc}"
    if version == "episodic-learning-v2" or not transition_valid:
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
