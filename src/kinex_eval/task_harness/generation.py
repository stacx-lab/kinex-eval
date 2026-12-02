"""Generate standard Harbor tasks for kinex-sim-owned episodes."""

import json
import re
import shutil
import tempfile
from pathlib import Path
from string import Template

import yaml

from kinex_eval.agent_adapters.instructions import SAVED_RESOURCES
from kinex_eval.extensions import load
from kinex_eval.io import write_json

from . import RUNTIME_SCHEMA
from .backends import BACKENDS
from .catalog import deployment
from .instructions import MARKER
from .openrua import episode_plan, supplement
from .ros_runtime import ACCESS, launch_options, step_limit, validate_catalog
from .ros_security import environment

STEP_UNIT = "native control steps"
# Backend prompts that carry their own control, timing and access guidance in place of harness.md.
# A launch-selected family's run names its instructions; compose refuses to start without them.
INSTRUCTIONS_VARIABLE = "${KINEX_EVAL_INSTRUCTIONS:?select kinex-eval run --instructions catalog or native}"
NATIVE_PROMPTS = {("robodojo", "native_detailed"): "robodojo-native-instruction.md",
                  ("robocasa", "native"): "robocasa-native-instruction.md"}


def task_name(source_path):
    name = Path(source_path).parent.name
    if not re.fullmatch(r"[0-9]{2}-[a-z0-9]+(?:-[a-z0-9]+)*", name):
        raise ValueError("Task definitions must live in numbered directories, e.g. 01-open-fridge")
    return name


def validate_task(path):
    from harbor.models.task.task import Task

    if not Task.is_valid_dir(Path(path)):
        raise ValueError(f"Harbor rejected task directory: {path}")
    return Task(Path(path))


def generate(benchmark, source, inventory, deployment_path, out, *, agent_image, identifiers=None):
    """Render Harbor tasks for curated definitions that the prepared inventory provides."""
    out = Path(out).resolve()
    if out.exists():
        raise ValueError("Output exists; use a new generation directory")
    selected, natives = validate_catalog(source, benchmark, inventory, identifiers)
    if not selected:
        raise ValueError("No tasks matched")
    spec = deployment(deployment_path, benchmark.backend)
    configuration = benchmark.environment.get("configuration")
    declared = spec.get("source_identities", {}).get("manifest", {}).get("configurations", {})
    if configuration is not None and configuration not in declared:
        raise ValueError(f"The prepared {benchmark.backend} simulator has no configuration {configuration!r} "
                         f"(its configurations: {', '.join(declared) or 'none'}); rebuild it with prepare-sim "
                         "after adding the configuration to kinex-sim")
    detailed = benchmark.protocol.instruction_source == "native_detailed"
    if spec.get("benchmark_runtime") != RUNTIME_SCHEMA:
        raise ValueError("Prepared images predate the shared task runtime; rerun kinex-eval prepare for this family")
    if detailed:
        expected = benchmark.protocol.evaluation["source"]["native_instruction_commit"]
        actual = spec.get("source_identities", {}).get("manifest", {}).get("source_revision")
        if actual != expected:
            raise ValueError("Prepared simulator differs from the native RoboDojo instruction revision")
    if not agent_image:
        raise ValueError("Provide a prepared agent image")
    extension = load(benchmark.extension)
    extended = {"extension": benchmark.extension} if extension else {}
    native_prompt = NATIVE_PROMPTS.get((benchmark.backend, benchmark.protocol.instruction_source))
    template_name = native_prompt or "ros-episode-instruction.md"
    template = Template((Path(__file__).parent / "templates" / template_name).read_text())
    backend = BACKENDS[benchmark.backend]
    tasks = []
    sessions = []
    for task, source_path in selected:
        plan = episode_plan(benchmark, task, natives)
        if benchmark.protocol.version == "openrua-v1":
            for episode in plan:
                evaluation = episode["evaluation"]
                suffix = f"-seed-{evaluation['trial_seed']}-layout-{evaluation['layout_slot']}"
                sessions.append((task, source_path, [episode], suffix))
        elif benchmark.protocol.version == "independent-evaluation-v1":
            for episode in plan:
                sessions.append((task, source_path, [episode], f"-seed-{episode['seed']}"))
        else:
            sessions.append((task, source_path, plan, ""))
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".generate-", dir=out.parent) as temporary:
        root = Path(temporary)
        if benchmark.protocol.version == "openrua-v1":
            write_json(root / "layout-manifest.json", {
                "schema": "kinex-eval/seeded-layouts/1",
                "episodes": [episode for _, _, plan, _ in sessions for episode in plan],
            })
        for task, source_path, plan, suffix in sessions:
            slug = task_name(source_path) + suffix
            generated_id = task["id"] + suffix
            directory = root / slug
            env = directory / "environment"
            private = env / "sim"
            (directory / "tests").mkdir(parents=True)
            private.mkdir(parents=True)
            episodes = []
            catalog_policy = policy = ("modified" if task["id"] in benchmark.protocol.instruction_overrides
                                       else "original_native")
            if benchmark.protocol.instruction_source != "catalog":
                policy = benchmark.protocol.instruction_source
            seeds = [item["seed"] for item in plan]
            # Each episode's step limit is its catalog task's in kinex-sim, upstream's evaluation horizon.
            limits = {step_limit(natives[item.get("launch_task", task["id"])]) for item in plan}
            if len(limits) != 1:
                raise ValueError(f"{task['id']}'s episodes have different kinex-sim step limits")
            maximum, = limits
            # Kinex stops at the protocol deadline; allow only accounting/export
            # cleanup before Harbor's hard cancellation of an OpenRUA session.
            agent_timeout = benchmark.protocol.safety_timeout_sec + (
                60 if benchmark.protocol.version == "openrua-v1" else 0)
            for index, planned in enumerate(plan, 1):
                episode = f"episode_{index:02d}"
                episodes.append({"task": task, **planned,
                                 "max_steps": maximum, "provider": "kinex-sim",
                                 **{key: benchmark.environment[key] for key in ("scene", "configuration")
                                    if key in benchmark.environment},
                                 **({"source_identities": spec["source_identities"]}
                                    if "source_identities" in spec else {})})
                step = directory / "steps" / episode
                (step / "workdir").mkdir(parents=True)
                (step / "tests").mkdir()
                if native_prompt:
                    instruction = template.substitute(goal=task["instruction"],
                        execution_mode=launch_options(episodes[-1])["execution_mode"])
                else:
                    instruction = template.substitute(
                        task_id=task["id"], goal=task["instruction"], max_steps=str(maximum),
                        step_unit=STEP_UNIT, timeout_seconds=benchmark.protocol.safety_timeout_sec,
                        saved_resources=SAVED_RESOURCES, environment_description=ACCESS,
                    )
                if benchmark.protocol.memory_retention == "reset" and not native_prompt:
                    instruction = instruction.replace(SAVED_RESOURCES,
                        "You may create tools, skills, and memos for this episode. "
                        "The entire generated workspace is cleared before the next episode.")
                if benchmark.protocol.version == "independent-evaluation-v1":
                    instruction = instruction.replace("Reuse your saved tools, skills, and memos.",
                        "This is an independent evaluation episode with a fresh workspace and conversation.")
                if benchmark.protocol.version == "openrua-v1" and not detailed:
                    policy = "native_with_openrua_supplements"
                    instruction = instruction.replace("Reuse your saved tools, skills, and memos.",
                                                       "This is an independent evaluation episode.")
                    instruction += ("\nUse only RGB images, camera calibration, robot proprioception and "
                                    "robot descriptions. Do not access depth, object CAD assets, hidden "
                                    "scene state, verifier information or external web resources.\n")
                if benchmark.protocol.previous_episode_feedback and index > 1:
                    instruction += ("\n## Previous episode feedback\n\n"
                        "Before acting, read the owner-verified result at "
                        f"`/run/kinex-eval/public/{episode}/previous-result.json`. "
                        "It describes the previous attempt, not the current scene. "
                        "Reconcile retained claims with that result; do not infer a physical "
                        "failure cause from a failed native verdict alone.\n")
                instruction = MARKER + instruction
                language = {"bindings": benchmark.protocol.instruction_bindings.get(task["id"], {}),
                            "prompt": instruction, **({"self_contained": True} if native_prompt else {})}
                if policy == "launch":
                    # Each run chooses: the reviewed goal, bound to the scene, or the native instruction.
                    episodes[-1]["instruction_templates"] = {"catalog": {"policy": catalog_policy, **language},
                                                             "native": {"policy": "native", **language}}
                else:
                    episodes[-1]["instruction_template"] = {"policy": policy, **language}
                if policy == "native_with_openrua_supplements":
                    episodes[-1]["instruction_template"]["supplement"] = supplement(
                        benchmark.protocol.evaluation, planned["native_task"])
                    reference = benchmark.protocol.evaluation["tasks"][task["id"]].get("reference_instruction")
                    if reference:
                        episodes[-1]["instruction_template"]["reference_instruction"] = reference
                (step / "instruction.md").write_text(instruction)
                (step / "workdir/instruction.md").write_text(instruction)
                setup = step / "workdir/setup.sh"
                setup.write_text("#!/bin/sh\nset -eu\n"
                                 "python -m kinex_eval.workspace\n"
                                 "rm -- \"$0\"\n")
                setup.chmod(0o755)
                test = step / "tests/test.sh"
                test.write_text("#!/bin/sh\nset -eu\nchmod -R go-rwx /tests\n"
                                f"/opt/agent-python/bin/python -I /tests/verify.py {index}\n")
                test.chmod(0o755)
            write_json(private / "coordinator.json", {
                "provider": "kinex-sim", "runtime_root": "/opt/kinex-sim", "episodes": episodes,
                "recording": benchmark.environment.get("recording", False), **extended,
            })
            (directory / "tests/verify.py").write_text(
                "from kinex_eval.task_harness.verifier import main\nraise SystemExit(main())\n"
            )
            protocol = {
                "provider": "kinex-sim",
                "episodes": len(plan), "seeds": list(seeds),
                "max_steps": maximum, "episode_specs": episodes,
                "version": benchmark.protocol.version,
                "safety_timeout_sec": benchmark.protocol.safety_timeout_sec,
                "recording": benchmark.environment.get("recording", False),
                "step_unit": STEP_UNIT,
                "required_recording_views": benchmark.environment.get("required_recording_views", []),
                "previous_episode_feedback": benchmark.protocol.previous_episode_feedback,
                "memory_retention": benchmark.protocol.memory_retention,
                "instruction_policy": policy,
                **({"evaluation_source": benchmark.protocol.evaluation["source"]}
                   if benchmark.protocol.version == "openrua-v1" else {}),
                **extended,
            }
            write_json(directory / "tests/protocol.json", protocol)
            toml = f'''schema_version = "1.4"
multi_step_reward_strategy = "final"
[task]
name = "kinex-eval/{slug}"
version = {json.dumps(benchmark.version)}
description = {json.dumps(task['instruction'])}
keywords = ["robotics", {json.dumps(benchmark.backend)}, "harbor", "interactive-control"]
[metadata]
provider = "kinex-sim"
backend = {json.dumps(benchmark.backend)}
task_id = {json.dumps(generated_id)}
base_task_id = {json.dumps(task['id'])}
protocol = {json.dumps(benchmark.protocol.version if benchmark.protocol.version != 'episodic-learning-v1' else 'episodic-learning')}
[agent]
user = "agent"
timeout_sec = {agent_timeout}
[verifier]
user = "root"
timeout_sec = 1800
[environment]
cpus = 4
memory_mb = 8192
storage_mb = 20480
gpus = 0
build_timeout_sec = 1800
'''
            toml += f'docker_image = {json.dumps(agent_image)}\n'
            for index in range(1, len(plan) + 1):
                toml += f'\n[[steps]]\nname = "episode_{index:02d}"\nmin_reward = {{valid = 1.0}}\n'
                # Harbor step defaults otherwise override the task's export budget.
                toml += '[steps.verifier]\nuser = "root"\ntimeout_sec = 1800\n'
            (directory / "task.toml").write_text(toml)
            command = ["/opt/bootstrap/bin/python", "-m", "kinex_eval.task_harness.coordinator",
                       "/opt/benchmark/coordinator.json"]
            compose = {"services": {
                "main": {"image": agent_image, "pull_policy": "never", "command": ["sleep", "infinity"],
                         "depends_on": {"sim": {"condition": "service_healthy"}},
                         "volumes": ["state:/run/kinex-eval"],
                         "environment": environment("/run/kinex-eval/public/security", "/agent"),
                         "security_opt": ["no-new-privileges:true"]},
                "sim": {"image": spec["image"], "user": "0:0", "pull_policy": "never",
                        "command": command,
                        "environment": {**spec.get("environment", {}), "PYTHONPATH": "/opt/benchmark",
                                        "PYTHONDONTWRITEBYTECODE": "1",
                                        **({"KINEX_EVAL_INSTRUCTIONS": INSTRUCTIONS_VARIABLE}
                                           if policy == "launch" else {})},
                        "volumes": ["./sim:/opt/benchmark:ro", "state:/run/kinex-eval"],
                        "shm_size": spec.get("runtime_options", {}).get("shm_size", "8gb"),
                        "healthcheck": {"test": ["CMD", "test", "-S", "/run/kinex-eval/private/control.sock"],
                                        "interval": "5s", "timeout": "5s", "retries": backend.healthcheck_retries},
                        "deploy": {"resources": {"reservations": {"devices": [{
                            "driver": "nvidia", "capabilities": ["gpu"],
                            "device_ids": ["${KINEX_EVAL_GPU:?select GPU}"],
                        }]}}}},
            }, "volumes": {"state": {}}}
            if benchmark.protocol.memory_retention == "reset":
                write_json(env / "workspace-ownership.json", {
                    "schema": "kinex-eval/generated-workspace/1", "path": "/workspace"})
                compose["services"]["main"]["volumes"].append(
                    "./workspace-ownership.json:/etc/kinex-eval/generated-workspace.json:ro")
            if extension:
                extension.configure_task(compose)
            (env / "docker-compose.yaml").write_text(yaml.safe_dump(compose, sort_keys=False))
            (directory / "README.md").write_text(
                f"# {generated_id}\n\n{len(plan)} episodes, "
                f"native step limit: {maximum}. "
                + ("Fresh conversations retain workspace artifacts. "
                   if benchmark.protocol.memory_retention == "retain" else
                   "The generated workspace is archived and cleared between fresh conversations. ")
                + "Native success is graded by the owner.\n"
            )
            validate_task(directory)
            tasks.append({"id": generated_id, "path": slug})
        shutil.move(str(root), str(out))
    return tasks
