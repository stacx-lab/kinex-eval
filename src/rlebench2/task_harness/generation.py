"""Generate standard Harbor tasks without RoboEnv's Harbor exporter."""

import json
import re
import shutil
import tempfile
from pathlib import Path
from string import Template

import yaml

from rlebench2.agent_adapters.instructions import SAVED_RESOURCES, environment_description
from rlebench2.io import copy_public, write_json
from rlebench2.roboenv import catalog, deployment

from . import RUNTIME_SCHEMA
from .backends import BACKENDS
from .instructions import MARKER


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


def generate(benchmark, source, catalog_root, deployment_path, out, *, agent_image, identifiers=None):
    out = Path(out).resolve()
    if out.exists():
        raise ValueError("Output exists; use a new generation directory")
    selected = catalog(source, benchmark, identifiers)
    if not selected:
        raise ValueError("No tasks matched")
    spec = deployment(deployment_path, benchmark.backend, benchmark.provider)
    if spec.get("benchmark_runtime") != RUNTIME_SCHEMA:
        raise ValueError("Prepared images predate the shared task runtime; rerun rlebench prepare for this family")
    if not agent_image:
        raise ValueError("Provide a prepared agent image")
    resources = Path(__file__).parent / "templates"
    backend = BACKENDS[benchmark.backend]
    bridge = benchmark.provider == "robobridge"
    ros = benchmark.provider == "rosbridge"
    from rlebench2.extensions import load
    extension = load(benchmark.extension)
    guidance = resources / f"{benchmark.backend}-control.md"
    control_guidance = guidance.read_text() if guidance.is_file() and not (bridge or ros) else ""
    tasks = []
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".generate-", dir=out.parent) as temporary:
        root = Path(temporary)
        for task, source_path in selected:
            if not (bridge or ros):
                from roboenv.tasks.resolve import resolve_task

                resolved = resolve_task(source_path, catalog=catalog_root)
            slug = task_name(source_path)
            if ros:
                from .ros_runtime import ACCESS

                description = ACCESS
            elif bridge:
                from .bridge_runtime import NATIVE_ACCESS

                description = NATIVE_ACCESS
            else:
                robot_facts = yaml.safe_load((resolved.robot / "workspace.yaml").read_text())
                profiles = [device.resolved_profile(resolved.robot) for device in resolved.bindings.devices]
                description = environment_description(robot_facts, profiles)
            directory = root / slug
            env = directory / "environment"
            private = env / "sim"
            (directory / "tests").mkdir(parents=True)
            private.mkdir(parents=True)
            if not (bridge or ros):
                robot = private / "catalog/robots" / task["robot"]
                copy_public(resolved.robot, robot)
                (robot / "bindings.yaml").write_text(yaml.safe_dump(resolved.bindings.as_dict()))
            episodes = []
            policy = ("modified" if task["id"] in benchmark.protocol.instruction_overrides
                      else "original_native")
            seeds = benchmark.protocol.task_seeds.get(task["id"], benchmark.protocol.seeds)
            for index, seed in enumerate(seeds, 1):
                episode = f"episode_{index:02d}"
                config = benchmark.episode(task, index - 1)
                maximum = benchmark.protocol.task_step_limits.get(task["id"], benchmark.environment["max_steps"])
                yaml_path = private / f"{episode}.yaml"
                yaml_path.write_text(yaml.safe_dump(config, sort_keys=False))
                episodes.append({"yaml": f"/opt/benchmark/{episode}.yaml", "seed": seed,
                                 "max_steps": maximum, "task": config, "provider": benchmark.provider,
                                 **({"extension": benchmark.extension} if extension else {}),
                                 **({"source_identities": spec["source_identities"]}
                                    if (bridge or ros) and "source_identities" in spec else {})})
                step = directory / "steps" / episode
                (step / "workdir").mkdir(parents=True)
                (step / "tests").mkdir()
                instruction = Template(resources.joinpath("ros-episode-instruction.md" if ros else "native-episode-instruction.md" if bridge else "episode-instruction.md").read_text()).substitute(
                    task_id=task["id"], goal=task["instruction"],
                    max_steps="no limit on" if maximum is None else str(maximum),
                    step_unit=backend.step_unit, control_guidance=control_guidance,
                    execution_guidance=(
                        "Execution mode is `realtime`: physics continues during reasoning and tool calls. "
                        "The world's `wait` action waits for the already-running simulation; it does not "
                        "grant additional time or pause physics. Buffered motion stops at its declared duration."
                        if benchmark.environment["realtime"] else
                        "Execution mode is `stepped`: idle simulation is frozen. Call the world's "
                        "`wait` action with `duration_s` to advance simulation time and execute pending buffers."
                    ),
                    timeout_seconds=benchmark.protocol.safety_timeout_sec,
                    saved_resources=SAVED_RESOURCES,
                    environment_description=description,
                )
                if benchmark.protocol.memory_retention == "reset":
                    instruction = instruction.replace(SAVED_RESOURCES,
                        "You may create tools, skills, and memos for this episode. "
                        "The entire generated workspace is cleared before the next episode.")
                if benchmark.protocol.previous_episode_feedback and index > 1:
                    instruction += ("\n## Previous episode feedback\n\n"
                        "Before acting, read the owner-verified result at "
                        f"`/run/rlebench/public/{episode}/previous-result.json`. "
                        "It describes the previous attempt, not the current scene. "
                        "Reconcile retained claims with that result; do not infer a physical "
                        "failure cause from a failed native verdict alone.\n")
                if extension:
                    instruction = extension.instruction(instruction, episodes[-1])
                instruction = MARKER + instruction
                episodes[-1]["instruction_template"] = {
                    "policy": policy, "bindings": benchmark.protocol.instruction_bindings.get(task["id"], {}),
                    "prompt": instruction,
                }
                (step / "instruction.md").write_text(instruction)
                (step / "workdir/instruction.md").write_text(instruction)
                setup = step / "workdir/setup.sh"
                setup.write_text("#!/bin/sh\nset -eu\n"
                                 "python -m rlebench2.workspace\n"
                                 "rm -- \"$0\"\n")
                setup.chmod(0o755)
                test = step / "tests/test.sh"
                test.write_text("#!/bin/sh\nset -eu\nchmod -R go-rwx /tests\n"
                                f"/opt/agent-python/bin/python -I /tests/verify.py {index}\n")
                test.chmod(0o755)
            write_json(private / "coordinator.json", {
                "provider": benchmark.provider, "port": benchmark.environment.get("port", 8123),
                **({"extension": benchmark.extension} if extension else {}),
                "catalog": "/opt/benchmark/catalog",
                "runtime_root": "/opt/rosbridge" if ros else "/opt/robobridge" if bridge else "/opt/roboenv/runtime",
                "interpreter": "/opt/sim-env/bin/python", "episodes": episodes,
                "python_path": [],
                "recording": benchmark.environment.get("recording", False),
            })
            (directory / "tests/verify.py").write_text(
                "from rlebench2.task_harness.verifier import main\nraise SystemExit(main())\n"
            )
            protocol = {
                "provider": benchmark.provider,
                **({"extension": benchmark.extension} if extension else {}),
                "episodes": benchmark.protocol.episodes, "seeds": list(seeds),
                "max_steps": maximum, "episode_specs": episodes,
                "version": benchmark.protocol.version,
                "safety_timeout_sec": benchmark.protocol.safety_timeout_sec,
                "realtime": benchmark.environment["realtime"],
                "recording": benchmark.environment.get("recording", False),
                "step_unit": backend.step_unit,
                "required_recording_views": benchmark.environment.get("required_recording_views", []),
                "previous_episode_feedback": benchmark.protocol.previous_episode_feedback,
                "memory_retention": benchmark.protocol.memory_retention,
                "instruction_policy": policy,
            }
            write_json(directory / "tests/protocol.json", protocol)
            toml = f'''schema_version = "1.4"
multi_step_reward_strategy = "final"
[task]
name = "rlebench/{benchmark.name + "-" if bridge else ""}{slug}"
version = {json.dumps(benchmark.version)}
description = {json.dumps(task['instruction'])}
keywords = ["robotics", {json.dumps(benchmark.backend)}, "harbor", "interactive-control"]
[metadata]
provider = {json.dumps(benchmark.provider)}
backend = {json.dumps(benchmark.backend)}
task_id = {json.dumps(task['id'])}
protocol = {json.dumps(benchmark.protocol.version if benchmark.protocol.version != 'episodic-learning-v1' else 'episodic-learning')}
[agent]
user = "agent"
timeout_sec = {benchmark.protocol.safety_timeout_sec}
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
            for index in range(1, benchmark.protocol.episodes + 1):
                toml += f'\n[[steps]]\nname = "episode_{index:02d}"\nmin_reward = {{valid = 1.0}}\n'
                # Harbor step defaults otherwise override the task's export budget.
                toml += '[steps.verifier]\nuser = "root"\ntimeout_sec = 1800\n'
            (directory / "task.toml").write_text(toml)
            sim_env = {**spec.get("environment", {}),
                       "PYTHONPATH": "/opt/benchmark",
                       "PYTHONDONTWRITEBYTECODE": "1"}
            if backend.evidence == "mujoco":
                sim_env["MUJOCO_GL"] = "egl"
            command = ["/opt/bootstrap/bin/python", "-m", "rlebench2.task_harness.coordinator",
                       "/opt/benchmark/coordinator.json"]
            volumes = ["./sim:/opt/benchmark:ro", "state:/run/rlebench"]
            compose = {"services": {
                "main": {"image": agent_image, "pull_policy": "never", "command": ["sleep", "infinity"],
                         "depends_on": {"sim": {"condition": "service_healthy"}},
                         "volumes": ["state:/run/rlebench"],
                         "environment": ({"ROBOBRIDGE_CONNECTION_FILE": "/run/rlebench/public/connection.json"}
                                         if bridge else {"ROBOENV_ENDPOINT": f"http://sim:{benchmark.environment.get('port', 8123)}"}),
                         "security_opt": ["no-new-privileges:true"]},
                "sim": {"image": spec["image"], "user": "0:0", "pull_policy": "never",
                        "command": command,
                        "environment": sim_env, "volumes": volumes,
                        "shm_size": spec.get("runtime_options", {}).get("shm_size", "4gb"),
                        "healthcheck": {"test": ["CMD", "test", "-S", "/run/rlebench/private/control.sock"],
                                        "interval": "5s", "timeout": "5s", "retries": backend.healthcheck_retries},
                        "deploy": {"resources": {"reservations": {"devices": [{
                            "driver": "nvidia", "capabilities": ["gpu"],
                            "device_ids": ["${RLEBENCH_GPU:?select GPU}"],
                        }]}}}},
            }, "volumes": {"state": {}}}
            if ros:
                from .ros_security import environment
                compose["services"]["main"]["environment"] = environment(
                    "/run/rlebench/public/security", "/agent")
            if extension:
                extension.configure_task(compose)
            if benchmark.protocol.memory_retention == "reset":
                write_json(env / "workspace-ownership.json", {
                    "schema": "rlebench/generated-workspace/1", "path": "/workspace"})
                compose["services"]["main"]["volumes"].append(
                    "./workspace-ownership.json:/etc/rlebench/generated-workspace.json:ro")
            (env / "docker-compose.yaml").write_text(yaml.safe_dump(compose, sort_keys=False))
            (directory / "README.md").write_text(
                f"# {task['id']}\n\n{benchmark.protocol.episodes} episodes, "
                f"Native step limit: {maximum}; null means unlimited. "
                + ("Fresh conversations retain workspace artifacts. "
                   if benchmark.protocol.memory_retention == "retain" else
                   "The generated workspace is archived and cleared between fresh conversations. ")
                + "Native success is graded by the owner.\n"
            )
            validate_task(directory)
            tasks.append({"id": task["id"], "path": slug})
        shutil.move(str(root), str(out))
    return tasks
