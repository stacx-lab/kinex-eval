"""rosbridge lifecycle and native evidence for the shared benchmark coordinator."""

import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import yaml

from rlebench2.io import read_json, write_json

from .instructions import resolve_instruction
from .ros_security import DOMAIN

ACCESS = """Use Kinex's ROS device profiles in `.kinex/devices/` and the robot
specification in `.kinex/workspace.yaml`. The adapter refreshes them each episode.
Use `kinex.communication` for typed topic publication, subscriptions and service
requests. Inspect operation schemas before acting. Load the provided devices;
they borrow the running simulator. Stop holds motion; it does not reset the world.
Improve existing tools, skills, and memos in place.
"""


def validate_catalog(source, benchmark, available, identifiers=None):
    from rlebench2.roboenv import catalog

    entries = {entry["id"]: entry for entry in read_json(Path(available) / "tasks.json")}
    for task, _ in catalog(source, benchmark, identifiers):
        native = entries.get(task["id"])
        if not native or native["robot"] != task["robot"]:
            raise ValueError(f"rosbridge does not provide the curated task/robot: {task['id']}")
        name = task["backend_kwargs"].get("task_name", task["id"].split("/", 1)[1])
        if (task["backend_kwargs"].get("task_config") is not None
                and native.get("task_config") != task["backend_kwargs"]["task_config"]):
            raise ValueError(f"rosbridge task configuration mismatch: {task['id']}")
        if native["native_task"] != name:
            raise ValueError(f"rosbridge native task mismatch: {task['id']}")
    return entries


def launch_options(spec, *, recording=None):
    backend = spec["task"]["id"].split("/", 1)[0]
    maximum = spec["max_steps"]
    if type(maximum) is not int or maximum <= (5 if backend == "libero" else 0):
        raise ValueError("rosbridge requires an explicit positive native control budget")
    if backend == "libero" and spec["task"]["backend_kwargs"].get("init_state_index") != 0:
        raise ValueError("rosbridge currently supports LIBERO initial-state index 0 only")
    return {"execution_mode": "stepped", "seed": spec["seed"], "stop_on_success": True,
            "max_steps": maximum - (5 if backend == "libero" else 0),
            "randomize": backend != "libero", "domain_id": DOMAIN, "timeout": 1800,
            **({"record": str(recording), "record_type": "mp4", "record_final_frame": True,
                "record_sync": True,
                "spectator_width": 720 if backend == "libero" else 960} if recording else {})}


class Running:
    def __init__(self, record, process, project):
        self.record, self.process, self.project = record, process, project
        self.closed = False

    def close(self):
        if not self.closed:
            from rosbridge.runs.api import stop

            self.record = stop(self.record["id"], project=self.project)
            self.process.wait(timeout=150)
            self.closed = True


def start(coordinator):
    from rosbridge.catalog.robots import setup
    from rosbridge.runs.api import launch

    from rlebench2.extensions import load

    from .ros_security import create

    extension = load(coordinator.config.get("extension"))

    spec = coordinator.config["episodes"][coordinator.index]
    number = coordinator.index + 1
    project = Path(coordinator.config["runtime_root"])
    public = coordinator.public / f"episode_{number:02d}"
    public.mkdir()
    setup(spec["task"]["robot"], public, project=project, domain_id=DOMAIN)
    if extension:
        extension.configure_public(public, domain_id=DOMAIN)
    profiles = []
    for path in sorted((public / ".kinex/devices").glob("*/profile.yaml")):
        profile = yaml.safe_load(path.read_text())
        profile["operations"].pop("reset", None)
        path.write_text(yaml.safe_dump(profile, sort_keys=False))
        profiles.append(profile)
    security = create(coordinator.private / f"security_{number:02d}",
                      coordinator.public / "security", profiles)
    previous = {key: os.environ.get(key) for key in security}
    recording = coordinator.private / f"recording_{number:02d}" if coordinator.config.get("recording") else None
    try:
        os.environ.update(security)
        options = launch_options(spec, recording=recording)
        if extension and hasattr(extension, "launch"):
            running = extension.launch(spec, project=project, options=options,
                                       private=coordinator.private / f"world_{number:02d}")
            record = running.record
        else:
            record, process = launch(spec["task"]["id"], project=project, options=options)
            running = Running(record, process, project)
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    coordinator.running = running
    try:
        initial = read_json(Path(record["run_file"]).parent / "episode-initialization.json")
        expected = launch_options(spec)
        if (initial["seed"] != spec["seed"] or initial["episode"] != 0
                or initial["max_steps"] != expected["max_steps"]):
            raise ValueError("rosbridge initialized a different episode or budget")
        metadata = initial["metadata"]
        description = {"task": {"id": spec["task"]["id"], "context": metadata.get("context", {}),
                                "native_instruction": metadata.get("instruction", "")}}
        instruction = resolve_instruction(spec, description)
        write_json(public / "instruction.json", instruction)
        write_json(Path(record["run_file"]).parent / "instruction.json", instruction)
        (public / "harness.md").write_text(ACCESS)
        if extension:
            extension.export_instruction(public, instruction, options)
        # Only public device facts and resolved language assignments cross this boundary.
        write_json(coordinator.public / "current.json", {
            "provider": "rosbridge", "episode": number,
            "episodes": len(coordinator.config["episodes"]), "directory": public.name,
            "max_steps": spec["max_steps"],
        })
        coordinator.initializations.append(initial)
        coordinator.index = number
    except BaseException:
        running.close()
        coordinator.running = None
        raise


def finish(coordinator, number):
    from rosbridge.runs.api import judge

    running = coordinator.running
    from rlebench2.extensions import load
    extension = load(coordinator.config.get("extension"))
    spec = coordinator.config["episodes"][number - 1]
    source = Path(running.record["run_file"]).parent
    target = coordinator.private / f"episode_{number:02d}"
    evidence = target / "evidence"
    evidence.mkdir(parents=True)
    report = {"episode": number, "seed": spec["seed"], "session": running.record["id"],
              "valid": False, "provider": "rosbridge"}
    try:
        running.close()
        if running.record["state"] != "stopped" or running.record.get("exit_code") != 0:
            raise ValueError("rosbridge did not stop cleanly")
        outcomes = extension.judge(running) if extension and hasattr(extension, "judge") else judge(
            running.record["id"], project=running.project)
        report.update(valid=True, terminal=outcomes,
                      initialization=coordinator.initializations[number - 1])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        coordinator.running = None
        for name in ("episode-results.jsonl", "episode-initialization.json", "instruction.json", "graph.log"):
            if (source / name).is_file():
                shutil.copy2(source / name, evidence / name)
        if extension and hasattr(extension, "collect_evidence"):
            extension.collect_evidence(running, evidence)
        recording = coordinator.private / f"recording_{number:02d}"
        if recording.exists():
            recording.rename(evidence / "recording")
    write_json(target / "result.json", report)
    coordinator.records.append(report)
    write_json(coordinator.private / "episodes.json", coordinator.records)
    return report


def validate_episode(record, *, spec, journal):
    expected = launch_options(spec)
    if record.get("valid") is not True or record.get("seed") != spec["seed"]:
        raise ValueError("Missing or mismatched rosbridge owner evidence")
    raw = Path(journal).read_bytes()
    if not raw.endswith(b"\n"):
        raise ValueError("Missing or truncated rosbridge native outcomes")
    outcomes = [json.loads(line) for line in raw.splitlines()]
    terminal = record["terminal"]
    initial = record["initialization"]
    if (len(outcomes) != 1 or terminal.get("episodes") != outcomes
            or terminal.get("id") != record["session"]):
        raise ValueError("rosbridge reset or crossed episode identities")
    result = outcomes[0]
    if (result.get("episode") != 0 or result.get("seed") != spec["seed"]
            or initial.get("episode") != 0 or initial.get("seed") != spec["seed"]
            or result.get("task") != initial.get("task")
            or initial.get("max_steps") != expected["max_steps"]
            or result.get("max_steps") != expected["max_steps"]):
        raise ValueError("rosbridge terminal identity or budget mismatch")
    native = spec["task"]["backend_kwargs"].get("task_name", spec["task"]["id"].split("/", 1)[1])
    if result["task"] != native:
        raise ValueError("rosbridge native task mismatch")
    steps, success, reward = result.get("step"), result.get("success"), result.get("reward")
    if (type(steps) is not int or not 0 <= steps <= expected["max_steps"]
            or type(success) is not bool or type(result.get("done")) is not bool
            or type(reward) not in (int, float) or not math.isfinite(reward) or not 0 <= reward <= 1):
        raise ValueError("Invalid rosbridge native verdict")
    reason = result.get("reason")
    if reason not in {"success", "max_steps", "episode_done", "stopped"}:
        raise ValueError("Invalid rosbridge termination reason")
    if ((reason == "success" and (not success or not result["done"]))
            or reason == "max_steps" and (steps != expected["max_steps"] or not result["done"])
            or reason == "episode_done" and not result["done"]
            or success and reason not in {"success", "stopped"}
            or reason == "stopped" and result["done"]):
        raise ValueError("rosbridge termination disagrees with its verdict")
    time_s, period = result.get("time_s"), initial.get("period_s")
    expected_period = .05 if spec["task"]["id"].startswith("libero/") else .04
    if (type(time_s) not in (int, float) or not math.isfinite(time_s)
            or type(period) not in (int, float) or not math.isfinite(period) or period <= 0
            or not math.isclose(period, expected_period, rel_tol=0, abs_tol=1e-9)
            or not math.isclose(time_s, steps * period, rel_tol=1e-6, abs_tol=1e-6)):
        raise ValueError("rosbridge native clock and step accounting disagree")
    initialization = initial.get("metadata", {}).get("initialization", {})
    if spec["task"]["id"].startswith("libero/"):
        if initialization != {"init_state_index": 0, "initialization_frames": 5}:
            raise ValueError("rosbridge LIBERO initialization mismatch")
        steps += 5
    elif spec["task"]["id"].startswith("robodojo/"):
        layouts = initialization.get("layout_ids", [])
        if (not layouts or initialization.get("requested_seed") != spec["seed"]
                or initialization.get("effective_layout") != layouts[spec["seed"] % len(layouts)]):
            raise ValueError("rosbridge RoboDojo saved layout mismatch")
    return {"success": success, "native_reward": reward, "initialization": initialization,
            "reason": "step_limit" if reason == "max_steps" else reason,
            "steps": steps, "step_limit": spec["max_steps"], "simulation_time_s": time_s}
