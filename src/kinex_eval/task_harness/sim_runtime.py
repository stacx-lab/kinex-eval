"""kinex-sim lifecycle and native evidence for the shared benchmark coordinator."""

import json
import math
import os
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

import yaml

from kinex_eval.io import read_json, write_json

from . import handson
from .backends import BACKENDS
from .instructions import resolve_instruction
from .ros_security import DOMAIN

# The task description kinex-sim gave for the episode (kinex-sim describe): owner evidence beside its outcomes.
DESCRIPTION = "episode-description.json"
ACCESS = """Use Kinex's ROS device profiles in `.kinex/devices/` and the robot
specification in `.kinex/workspace.yaml`. The adapter refreshes them each episode.
In Kinex programs, use `device(name)` for the topics, services and actions
declared in the device profile. The provided devices borrow the running
simulator. A device stop holds motion and lets you recover within the episode.
Improve existing tools, skills, and memos in place.
"""


def validate_catalog(source, benchmark, available, identifiers=None):
    """Curated tasks that the prepared kinex-sim inventory provides."""
    from .catalog import catalog

    entries = {entry["id"]: entry for entry in read_json(Path(available) / "tasks.json")}
    selected = catalog(source, benchmark, identifiers)
    for task, _ in selected:
        native = entries.get(task["id"])
        if native is None:
            raise ValueError(f"kinex-sim does not provide the curated task: {task['id']}")
        step_limit(native)
        if benchmark.backend == "handson" and native["native_task"] != handson.plan(
                benchmark.protocol, task["id"])["task"]:
            raise ValueError("HandsOn catalog task and native name disagree")
        if benchmark.protocol.version == "robodojo-v1":
            from .robodojo import episode_plan

            episode_plan(benchmark, task, entries)
    return selected, entries


def backend_name(spec):
    return spec["task"]["id"].split("/", 1)[0]


def step_limit(entry):
    """A catalog task's stepped step limit: kinex-sim's catalog states it as max_steps, upstream's horizon."""
    limit = entry.get("max_steps")
    if type(limit) is not int or limit <= 0:
        raise ValueError(f"kinex-sim's catalog gives {entry.get('id')} no step limit; a stepped evaluation needs one")
    return limit


def launch_options(spec, *, recording=None):
    """kinex-sim launch options: by default a stepped episode, which kinex-sim limits to its catalog task's
    max_steps, ending at the native evaluator's termination (early_stop); kinex-sim makes a stepped recording
    synchronous. A run's own options (sim_options) come last, as they were given."""
    backend = backend_name(spec)
    return {"execution_mode": "stepped", "seed": spec["seed"], "early_stop": True,
            **({"configuration": spec["configuration"]} if spec.get("configuration") is not None else {}),
            **({"scene": spec["scene"]} if spec.get("scene") else {}),
            "domain_id": DOMAIN, "timeout": 1800,
            **({"record": str(recording), "record_type": "mp4",
                "record_size": f"{BACKENDS[backend].spectator_width}x720"} if recording else {}),
            **spec.get("launch", {})}


def episode_spec(spec):
    """The episode with the instruction template its run chose (KINEX_EVAL_INSTRUCTIONS: catalog or native) where
    its family offers both the reviewed goal and the native instruction."""
    if "instruction_templates" not in spec:
        return spec
    choice = os.environ.get("KINEX_EVAL_INSTRUCTIONS")
    if choice not in spec["instruction_templates"]:
        raise ValueError("Select the run's instructions: kinex-eval run --instructions catalog or native")
    return {**spec, "instruction_template": spec["instruction_templates"][choice], "instructions": choice}


def public_task(spec, described):
    """What an episode's instruction may draw on: the instructions kinex-sim described and the public scene context
    it states, if any."""
    task = {"id": spec["task"]["id"], "native_instruction": described.get("instruction", ""),
            "detailed_instruction": described.get("detailed_instruction")}
    if "context" in described:
        task["context"] = described["context"]
    return task


def validate_description(spec, description):
    """The episode kinex-sim describes is the one the spec asks for: its task, seed and catalog task, a stepped
    episode at the backend's control period with the spec's step limit and native termination, the launch's
    configuration and scene, and what the backend initialized, which it returns."""
    episode = description.get("episode") if isinstance(description, dict) else None
    if not isinstance(episode, dict):
        raise ValueError("kinex-sim described no episode; it predates the describe protocol")
    selection = spec.get("launch_task", spec["task"]["id"])
    period = episode.get("period_s")
    options = launch_options(spec)
    expected = {"task": spec["native_task"], "seed": spec["seed"], "task_id": selection,
                "execution_mode": options["execution_mode"], "max_steps": spec["max_steps"],
                "early_stop": bool(options["early_stop"]),
                "configuration": spec.get("configuration"), "scene": spec.get("scene") or {}}
    actual = {"task": description.get("task"), "seed": description.get("seed"),
              **{key: episode.get(key) for key in expected if key not in ("task", "seed")}}
    if actual != expected:
        mismatched = sorted(key for key in expected if actual[key] != expected[key])
        raise ValueError(f"kinex-sim initialized a different episode: {', '.join(mismatched)}")
    if (type(period) not in (int, float) or not math.isfinite(period)
            or not math.isclose(period, BACKENDS[backend_name(spec)].period_s, rel_tol=0, abs_tol=1e-9)):
        raise ValueError("kinex-sim's control period differs from the backend's")
    if spec.get("instruction_template", {}).get("policy") == "native_detailed":
        if episode.get("source_revision") != spec["source_identities"]["manifest"]["source_revision"]:
            raise ValueError("Initialized RoboDojo revision differs from the prepared simulator")
    if backend_name(spec) == "handson":
        revision = spec.get("source_identities", {}).get("manifest", {}).get("source_revision")
        if revision and episode.get("source_revision") != revision:
            raise ValueError("HandsOn source revision differs from the prepared simulator")
    return validate_initialization(spec, description)


@contextmanager
def environment(values):
    """os.environ with values over it, restored afterwards."""
    previous = {key: os.environ.get(key) for key in values}
    try:
        os.environ.update(values)
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class Running:
    def __init__(self, record, process, project, security):
        # security: the owner's ROS enclave environment, with which it may call the world itself.
        self.record, self.process, self.project, self.security = record, process, project, security
        self.closed = False

    def close(self):
        if not self.closed:
            from kinex_sim.runs.api import stop

            self.record = stop(self.record["id"], project=self.project)
            self.process.wait(timeout=150)
            self.closed = True


def start(coordinator):
    from kinex_sim.catalog.robots import setup
    from kinex_sim.runs.api import describe, launch

    from kinex_eval.extensions import load

    from .ros_security import create

    extension = load(coordinator.config.get("extension"))
    spec = episode_spec(coordinator.config["episodes"][coordinator.index])
    number = coordinator.index + 1
    project = Path(coordinator.config["runtime_root"])
    public = coordinator.public / f"episode_{number:02d}"
    public.mkdir()
    selection = spec.get("launch_task", spec["task"]["id"])
    is_handson = backend_name(spec) == "handson"
    workspace = setup(selection, public, seed=spec["seed"], project=project, domain_id=DOMAIN,
                      configuration=spec.get("configuration"))
    # Launch and verify the configuration resolved by setup(), including aliases. spec may be the run's choice of
    # instructions over the stored episode (episode_spec): the stored episode records the configuration too.
    if is_handson or coordinator.options or workspace["configuration"] != spec.get("configuration"):
        spec["configuration"] = workspace["configuration"]
        coordinator.config["episodes"][coordinator.index]["configuration"] = workspace["configuration"]
        write_json(coordinator.private / "sim.json", {"options": coordinator.options,
                                                      "episodes": coordinator.config["episodes"]})
    if extension:
        # Extension devices join the episode's profiles before its DDS permissions are signed.
        extension.configure_public(public, domain_id=DOMAIN)
    profiles = []
    for path in sorted((public / ".kinex/devices").glob("*/profile.yaml")):
        profile = yaml.safe_load(path.read_text())
        profile["operations"].pop("reset", None)
        path.write_text(yaml.safe_dump(profile, sort_keys=False))
        profiles.append(profile)
    security = create(coordinator.private / f"security_{number:02d}",
                      coordinator.public / "security", profiles)
    recording = coordinator.private / f"recording_{number:02d}" if coordinator.config.get("recording") else None
    with environment(security):
        try:
            record, process = launch(selection, project=project, options=launch_options(spec, recording=recording))
        except RuntimeError as error:
            if is_handson:
                handson.record_launch_error(spec, error)
            raise
    running = Running(record, process, project, security)
    coordinator.running = running
    try:
        # The episode kinex-sim initialized, checked before any model call; its instructions are the agent's.
        described = describe(DOMAIN, project=project)
        write_json(Path(record["run_file"]).parent / DESCRIPTION, described)
        validate_description(spec, described)
        # A stepped recording is synchronous; a realtime one cannot hold the world, so its frames may drop.
        stepped = launch_options(spec)["execution_mode"] == "stepped"
        if bool(described["episode"].get("recording")) != bool(recording) or recording and stepped and (
                described["episode"]["recording"].get("sync") is not True):
            raise ValueError("kinex-sim's recording is missing, unexpected, or not synchronous")
        instruction = resolve_instruction(spec, {"task": public_task(spec, described)})
        if is_handson:
            instruction.pop("task_id")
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
        coordinator.descriptions.append(described)
        coordinator.index = number
    except BaseException:
        running.close()
        coordinator.running = None
        raise


def finish(coordinator, number):
    from kinex_sim.runs.api import judge

    running = coordinator.running
    spec = coordinator.config["episodes"][number - 1]
    is_handson = spec.get("evaluation", {}).get("protocol") == handson.PROTOCOL
    source = Path(running.record["run_file"]).parent
    target = coordinator.private / f"episode_{number:02d}"
    evidence = target / "evidence"
    evidence.mkdir(parents=True)
    report = {"episode": number, "seed": spec["seed"], "session": running.record["id"],
              "valid": False, "provider": "kinex-sim",
              **({"instructions": episode_spec(spec)["instructions"]} if "instruction_templates" in spec else {})}
    try:
        try:
            if spec.get("hold_to_step_limit"):
                hold_to_step_limit(running, source / "episode-results.jsonl")
        finally:
            running.close()
        if running.record["state"] != "stopped" or running.record.get("exit_code") != 0:
            raise ValueError("kinex-sim did not stop cleanly")
        outcomes = judge(running.record["id"], project=running.project)
        report.update(valid=True, terminal=outcomes, description=coordinator.descriptions[number - 1])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        coordinator.running = None
        for name in ("episode-results.jsonl", DESCRIPTION, "instruction.json", "graph.log"):
            if (source / name).is_file():
                shutil.copy2(source / name, evidence / name)
        if is_handson and (source / "handson").is_dir():
            shutil.copytree(source / "handson", evidence / "handson", ignore=shutil.ignore_patterns("scene-cache"))
        recording = coordinator.private / f"recording_{number:02d}"
        if recording.exists():
            recording.rename(evidence / "recording")
    write_json(target / "result.json", report)
    coordinator.records.append(report)
    write_json(coordinator.private / "episodes.json", coordinator.records)
    return report


def hold_to_step_limit(running, journal):
    """Run on an episode its agent left before it ended: the robot holds as left and the world advances to its step
    limit, or to its native end, as upstream's evaluation runs every episode. The agent's processes have stopped."""
    from kinex_sim.runs.api import execute

    if journal.is_file() and journal.read_text().strip():
        return  # it ended while the agent ran
    source = (Path(__file__).parent / "hold_to_step_limit.py").read_text()
    with environment(running.security):
        command = ["python", "-c", source, str(journal)]
        if running.record.get("simulator") == "handson":
            # The longest native horizon is 7200 steps, up to a second per step on a shared GPU.
            command.append("9600")
        code = execute(running.record["id"], command, project=running.project)
    if code != 0 or not (journal.is_file() and journal.read_text().strip()):
        raise RuntimeError(f"The world did not run the episode to its end (exit code {code})")


def validate_initialization(spec, description):
    """What the backend resolved from the task, seed and scene, as kinex-sim describes it."""
    backend = backend_name(spec)
    episode = description["episode"]
    initialization = episode.get("initialization") or {}
    if backend == "libero":
        valid = initialization == {"init_state_index": 0, "initialization_frames": 5}
    elif backend == "robodojo":
        layouts, layout = initialization.get("layouts"), initialization.get("layout_id")
        valid = type(layouts) is int and layouts > 0 and type(layout) is int
        if spec.get("evaluation", {}).get("protocol") == "robodojo-v1" and not spec.get("seed_from_run"):
            # The planned seed names a saved layout, without wrapping.
            valid = valid and spec["seed"] < layouts
            expected = spec["evaluation"]
            if expected.get("layout_sampling"):
                valid = (valid and layout == expected["layout_id"]
                         and all(initialization.get(key) == expected[key]
                                 for key in ("native_eval_seed", "layout_file", "layout_sha256")))
    elif backend in ("robotwin", "robotwin-plus"):
        # Seed k is upstream evaluation's k-th screened scene of the task, whose native seed kinex-sim names from
        # its seed table.
        native = initialization.get("native_seed")
        valid = set(initialization) == {"native_seed"} and type(native) is int and native >= 0
    elif backend == "handson":
        candidate = spec["seed"]
        native = handson.public_seed(spec["native_task"], candidate)
        valid = (type(candidate) is int and type(initialization.get("native_seed")) is int
                 and initialization == {"native_seed": native}
                 and spec["evaluation"].get("candidate") == candidate and spec["evaluation"].get("seed") == native)
    elif backend == "behavior":
        valid = set(initialization) == {"instance"} and type(initialization["instance"]) is int
    elif backend == "robocasa":
        split = (spec.get("scene") or {}).get("split")
        bounds = {"target": (1, 10), "pretrain": (11, 60), "all": (1, 60), None: (1, 60)}[split]
        layout, style = initialization.get("layout_id"), initialization.get("style_id")
        valid = (initialization.get("split") == split
                 and all(type(value) is int and bounds[0] <= value <= bounds[1] for value in (layout, style))
                 and (split != "target" or layout == style))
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
    described = record["description"]
    if (len(outcomes) != 1 or terminal.get("episodes") != outcomes
            or terminal.get("id") != record["session"]):
        raise ValueError("kinex-sim recorded more than one episode or crossed run identities")
    result = outcomes[0]
    initialization = validate_description(spec, described)
    if result.get("task") != described["task"] or result.get("seed") != described["seed"]:
        raise ValueError("kinex-sim's episode record names another task or seed than its description")
    reason = result.get("reason")
    if reason == "error" or "error" in result:
        raise ValueError(f"kinex-sim episode ended by a simulator error: {result.get('error')}")
    steps, success, reward = result.get("step"), result.get("success"), result.get("reward")
    if (type(steps) is not int or steps < 0 or maximum is not None and steps > maximum
            or type(success) is not bool or type(result.get("done")) is not bool
            or type(reward) not in (int, float) or not math.isfinite(reward) or not 0 <= reward <= 1):
        raise ValueError("Invalid kinex-sim native verdict")
    if reason not in {"success", "failure", "max_steps", "timeout", "stopped"}:
        raise ValueError("Invalid kinex-sim termination reason")
    if reason == "stopped" and spec.get("hold_to_step_limit"):
        raise ValueError("kinex-sim stopped a held episode before its end")
    if ((reason == "success" and (not success or not result["done"]))
            or reason in {"max_steps", "timeout"} and (maximum is None or steps != maximum or not result["done"])
            or success and reason not in {"success", "stopped"}
            or reason == "failure" and (success or not result["done"])
            or reason == "stopped" and result["done"]):
        raise ValueError("kinex-sim termination disagrees with its verdict")
    time_s, period = result.get("time_s"), described["episode"]["period_s"]
    if (type(time_s) not in (int, float) or not math.isfinite(time_s)
            or not math.isclose(time_s, steps * period, rel_tol=1e-6, abs_tol=1e-6)):
        raise ValueError("kinex-sim native clock and step accounting disagree")
    report = {"success": success, "native_reward": reward,
              "initialization": initialization,
              "reason": "step_limit" if reason in {"max_steps", "timeout"} else reason,
              "steps": steps, "step_limit": maximum, "simulation_time_s": time_s}
    if backend_name(spec) == "robocasa":
        # The episode record states the kitchen it ran in: the one kinex-sim described at the start.
        scene = {key: result.get(key) for key in ("split", "layout_id", "style_id")}
        if scene != initialization:
            raise ValueError("kinex-sim RoboCasa episode ran in a different kitchen than it described")
        report["scene"] = scene
    if backend_name(spec) == "handson":
        if type(result.get("native_seed")) is not int or result["native_seed"] != initialization["native_seed"]:
            raise ValueError("HandsOn terminal native seed differs from its candidate")
        report.update(evaluation=spec["evaluation"], native_task=spec["native_task"])
    elif "evaluation" in spec:
        # kinex-sim makes RoboDojo's final check, as upstream does at the step limit, when the agent ends first.
        if reason == "stopped" and result.get("final_checked") is not True:
            raise ValueError("Missing RoboDojo final check")
        report.update(evaluation=spec["evaluation"], score=100 * reward, native_task=spec["native_task"])
    if event := (spec.get("scene") or {}).get("event"):
        # The verdict is the event's; the episode record also says what became of the change and of the native check.
        if (result.get("event") or {}).get("kind") != event or type(result.get("native_success")) is not bool:
            raise ValueError("kinex-sim's episode record lacks the scene's event")
        report.update(event=result["event"], native_success=result["native_success"])
    if "q_score" in result:
        report["q_score"] = result["q_score"]
    return report
