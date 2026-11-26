"""kinex-sim lifecycle and native evidence for the shared benchmark coordinator."""

import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import yaml

from kinex_eval.io import read_json, write_json

from .backends import BACKENDS
from .instructions import resolve_instruction
from .ros_security import DOMAIN

ACCESS = """Use Kinex's ROS device profiles in `.kinex/devices/` and the robot
specification in `.kinex/workspace.yaml`. The adapter refreshes them each episode.
In Kinex programs, use `device(name)` for the topics, services and actions
declared in the device profile. The provided devices borrow the running
simulator. A device stop holds motion and lets you recover within the episode.
Improve existing tools, skills, and memos in place.
"""


def validate_catalog(source, benchmark, available, identifiers=None):
    """Curated tasks and robots that the prepared kinex-sim inventory provides."""
    from .catalog import catalog

    entries = {entry["id"]: entry for entry in read_json(Path(available) / "tasks.json")}
    selected = catalog(source, benchmark, identifiers)
    for task, _ in selected:
        native = entries.get(task["id"])
        if not native or native["robot"] != task["robot"]:
            raise ValueError(f"kinex-sim does not provide the curated task/robot: {task['id']}")
        if benchmark.protocol.version == "openrua-v1":
            from .openrua import episode_plan

            episode_plan(benchmark, task, entries)
    return selected, entries


def backend_name(spec):
    return spec["task"]["id"].split("/", 1)[0]


def launch_options(spec, *, recording=None):
    backend = backend_name(spec)
    maximum = spec["max_steps"]
    if type(maximum) is not int or maximum <= 0:
        raise ValueError("kinex-sim requires an explicit positive native control budget")
    scene = spec.get("scene", {"seed_mode": "native"} if backend == "robotwin" else {})
    return {"execution_mode": "stepped", "seed": spec["seed"], "stop_on_success": True,
            **({"configuration": spec["configuration"]} if "configuration" in spec else {}),
            **({"scene": scene} if scene else {}),
            **({"early_stop": True, "verifier_feedback": False, "finalize_on_stop": True}
               if spec.get("evaluation", {}).get("protocol") == "openrua-v1" else {}),
            "max_steps": maximum, "randomize": backend != "libero", "domain_id": DOMAIN, "timeout": 1800,
            **({"record": str(recording), "record_type": "mp4", "record_final_frame": True,
                "record_sync": True, "record_size": f"{BACKENDS[backend].spectator_width}x720"}
               if recording else {})}


class Running:
    def __init__(self, record, process, project):
        self.record, self.process, self.project = record, process, project
        self.closed = False

    def close(self):
        if not self.closed:
            from kinex_sim.runs.api import stop

            self.record = stop(self.record["id"], project=self.project)
            self.process.wait(timeout=150)
            self.closed = True


def start(coordinator):
    from kinex_sim.catalog.robots import setup
    from kinex_sim.runs.api import launch

    from .ros_security import create

    spec = coordinator.config["episodes"][coordinator.index]
    number = coordinator.index + 1
    project = Path(coordinator.config["runtime_root"])
    public = coordinator.public / f"episode_{number:02d}"
    public.mkdir()
    selection = spec.get("launch_task", spec["task"]["id"])
    setup(selection, public, seed=spec["seed"], project=project, domain_id=DOMAIN,
          configuration=spec.get("configuration"))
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
        record, process = launch(selection, project=project,
                                 options=launch_options(spec, recording=recording))
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    running = Running(record, process, project)
    coordinator.running = running
    try:
        initial = read_json(Path(record["run_file"]).parent / "episode-initialization.json")
        if (initial["task"] != spec["native_task"] or initial["seed"] != spec["seed"]
                or initial["max_steps"] != spec["max_steps"]):
            raise ValueError("kinex-sim initialized a different task, seed or budget")
        metadata = initial["metadata"]
        if spec["instruction_template"]["policy"] == "native_detailed":
            expected = spec["source_identities"]["manifest"]["source_revision"]
            if metadata.get("native_source", {}).get("revision") != expected:
                raise ValueError("Initialized RoboDojo revision differs from the prepared simulator")
        description = {"task": {"id": spec["task"]["id"], "context": metadata.get("context", {}),
                                "native_instruction": metadata.get("instruction", ""),
                                "detailed_instruction": metadata.get("detailed_instruction")}}
        instruction = resolve_instruction(spec, description)
        write_json(public / "instruction.json", instruction)
        write_json(Path(record["run_file"]).parent / "instruction.json", instruction)
        self_contained = (instruction["policy"] == "native_detailed"
                          or spec["instruction_template"].get("self_contained", False))
        (public / "harness.md").write_text("" if self_contained else ACCESS)
        # Only public device facts and resolved language assignments cross this boundary.
        write_json(coordinator.public / "current.json", {
            "provider": "kinex-sim", "episode": number,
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
    from kinex_sim.runs.api import judge

    running = coordinator.running
    spec = coordinator.config["episodes"][number - 1]
    source = Path(running.record["run_file"]).parent
    target = coordinator.private / f"episode_{number:02d}"
    evidence = target / "evidence"
    evidence.mkdir(parents=True)
    report = {"episode": number, "seed": spec["seed"], "session": running.record["id"],
              "valid": False, "provider": "kinex-sim"}
    try:
        running.close()
        if running.record["state"] != "stopped" or running.record.get("exit_code") != 0:
            raise ValueError("kinex-sim did not stop cleanly")
        outcomes = judge(running.record["id"], project=running.project)
        report.update(valid=True, terminal=outcomes,
                      initialization=coordinator.initializations[number - 1])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        coordinator.running = None
        for name in ("episode-results.jsonl", "episode-initialization.json", "instruction.json", "graph.log"):
            if (source / name).is_file():
                shutil.copy2(source / name, evidence / name)
        recording = coordinator.private / f"recording_{number:02d}"
        if recording.exists():
            recording.rename(evidence / "recording")
    write_json(target / "result.json", report)
    coordinator.records.append(report)
    write_json(coordinator.private / "episodes.json", coordinator.records)
    return report


def validate_initialization(spec, initial):
    backend = backend_name(spec)
    initialization = initial.get("metadata", {}).get("initialization", {})
    if backend == "libero":
        valid = initialization == {"init_state_index": 0, "initialization_frames": 5}
    elif backend == "robodojo":
        layouts = initialization.get("layout_ids", [])
        valid = (bool(layouts) and initialization.get("requested_seed") == spec["seed"]
                 and initialization.get("effective_layout") == layouts[spec["seed"] % len(layouts)])
        if spec.get("evaluation", {}).get("protocol") == "openrua-v1":
            valid = (valid and spec["seed"] < len(layouts)
                     and initial.get("verifier_feedback") is False
                     and initial.get("finalize_on_stop") is True
                     and initial.get("early_stop") is True)
            expected = spec["evaluation"]
            if expected.get("layout_sampling"):
                valid = (valid and initialization.get("effective_layout") == expected["layout_id"]
                         and all(initialization.get(key) == expected[key]
                                 for key in ("native_eval_seed", "layout_file", "layout_sha256")))
    elif backend == "robotwin":
        valid = initialization.get("requested_seed") == spec["seed"]
        # Earlier receipts recorded only the requested seed, which was passed directly to setup_demo.
        if "scene" in spec or "native_seed" in initialization:
            valid = valid and initialization.get("native_seed") == spec["seed"]
    elif backend == "behavior":
        valid = initialization.get("requested_seed") == spec["seed"] and type(initialization.get("instance")) is int
    else:
        valid = initialization == {}
    if not valid:
        raise ValueError(f"kinex-sim {backend} initialization mismatch")
    return initialization


def validate_episode(record, *, spec, journal):
    maximum = spec["max_steps"]
    if record.get("valid") is not True or record.get("seed") != spec["seed"]:
        raise ValueError("Missing or mismatched kinex-sim owner evidence")
    raw = Path(journal).read_bytes()
    if not raw.endswith(b"\n"):
        raise ValueError("Missing or truncated kinex-sim native outcomes")
    outcomes = [json.loads(line) for line in raw.splitlines()]
    terminal = record["terminal"]
    initial = record["initialization"]
    if (len(outcomes) != 1 or terminal.get("episodes") != outcomes
            or terminal.get("id") != record["session"]):
        raise ValueError("kinex-sim recorded more than one episode or crossed run identities")
    result = outcomes[0]
    if (result.get("task") != spec["native_task"] or initial.get("task") != spec["native_task"]
            or result.get("seed") != spec["seed"] or initial.get("seed") != spec["seed"]
            or initial.get("max_steps") != maximum or result.get("max_steps") != maximum):
        raise ValueError("kinex-sim terminal identity or budget mismatch")
    reason = result.get("reason")
    if reason == "error" or "error" in result:
        raise ValueError(f"kinex-sim episode ended by a simulator error: {result.get('error')}")
    steps, success, reward = result.get("step"), result.get("success"), result.get("reward")
    if (type(steps) is not int or not 0 <= steps <= maximum
            or type(success) is not bool or type(result.get("done")) is not bool
            or type(reward) not in (int, float) or not math.isfinite(reward) or not 0 <= reward <= 1):
        raise ValueError("Invalid kinex-sim native verdict")
    if reason not in {"success", "failure", "max_steps", "timeout", "stopped"}:
        raise ValueError("Invalid kinex-sim termination reason")
    if ((reason == "success" and (not success or not result["done"]))
            or reason in {"max_steps", "timeout"} and (steps != maximum or not result["done"])
            or success and reason not in {"success", "stopped"}
            or reason == "failure" and (success or not result["done"])
            or reason == "stopped" and result["done"]):
        raise ValueError("kinex-sim termination disagrees with its verdict")
    time_s, period = result.get("time_s"), initial.get("period_s")
    if (type(time_s) not in (int, float) or not math.isfinite(time_s)
            or type(period) not in (int, float) or not math.isfinite(period)
            or not math.isclose(period, BACKENDS[backend_name(spec)].period_s, rel_tol=0, abs_tol=1e-9)
            or not math.isclose(time_s, steps * period, rel_tol=1e-6, abs_tol=1e-6)):
        raise ValueError("kinex-sim native clock and step accounting disagree")
    report = {"success": success, "native_reward": reward,
              "initialization": validate_initialization(spec, initial),
              "reason": "step_limit" if reason in {"max_steps", "timeout"} else reason,
              "steps": steps, "step_limit": maximum, "simulation_time_s": time_s}
    if backend_name(spec) == "robocasa" and "scene" in spec:
        split = spec["scene"]["split"]
        layout, style = result.get("layout_id"), result.get("style_id")
        bounds = {"target": (1, 10), "pretrain": (11, 60), "all": (1, 60)}[split]
        if (result.get("split") != split or not math.isclose(period, .05)
                or any(type(value) is not int or not bounds[0] <= value <= bounds[1]
                       for value in (layout, style))
                or split == "target" and layout != style):
            raise ValueError("kinex-sim RoboCasa scene split or control period mismatch")
        report["scene"] = {"split": split, "layout_id": layout, "style_id": style}
    if "evaluation" in spec:
        if reason == "stopped" and result.get("final_checked") is not True:
            raise ValueError("Missing RoboDojo final check")
        report.update(evaluation=spec["evaluation"], score=100 * reward, native_task=spec["native_task"])
    if "q_score" in result:
        report["q_score"] = result["q_score"]
    return report
