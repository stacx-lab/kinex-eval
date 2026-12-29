"""Generate standard Harbor tasks for kinex-sim-owned episodes."""

import json
import re
import shutil
import tempfile
from pathlib import Path
from string import Template

import yaml

from kinex_eval.extensions import load
from kinex_eval.io import write_json

from . import RUNTIME_SCHEMA, handson
from .backends import BACKENDS
from .catalog import deployment
from .egress import PORT as EGRESS_PORT
from .egress import VARIABLE as EGRESS_VARIABLE
from .instructions import MARKER
from .robodojo import PROTOCOL as ROBODOJO
from .robodojo import episode_plan
from .ros_security import environment
from .sim_images import asset_mount
from .sim_runtime import step_limit, validate_catalog

STEP_UNIT = "native control steps"
# A launch-selected family's run names its instructions; compose refuses to start without them.
INSTRUCTIONS_VARIABLE = "${KINEX_EVAL_INSTRUCTIONS:?select kinex-eval run --instructions catalog or native}"
# A closed-book family (environment.closed_book): the agent consults nothing but its model. Its container's network
# is internal; the one route out is a proxy (egress.py) that tunnels to the hosts of the run's model endpoint, which
# kinex-eval run names and without which compose refuses to start; the Kinex adapter withholds the web tools.
EGRESS_NETWORK = "kinex-eval-egress"
EGRESS_HOSTS = "${%s:?launch closed-book tasks with kinex-eval run}" % EGRESS_VARIABLE
# Every family's episode prompt: its goal and one paragraph on time and the final response. It is self-contained,
# so harness.md stays empty.
TEMPLATE = Template((Path(__file__).parent / "templates" / "episode-instruction.md").read_text())
# What the prompt says the agent's final response does, by environment.hold_to_step_limit.
FINAL_RESPONSE = {
    False: "Your final response ends the episode and the scene is evaluated as you leave it, so give it only when "
           "public evidence supports every requirement or after the episode has ended.",
    True: "Your final response ends your control, not the episode: the robot keeps your last commands and goals "
          "until `used_s` reaches `max_s`, and the scene is evaluated until then. Give it only when public evidence "
          "supports every requirement or after the episode has ended.",
}
# What it says instead for a family that opts in with environment.announce_stop_on_success: the stepped episode's
# clock and its native stop on success, under which a final response while the episode runs is a failure.
ANNOUNCED_STOP = ("The simulation advances only while you await a device goal or `world.wait(seconds)`; reading "
                  "cameras or device feedback takes no simulation time. The episode ends by itself as soon as the "
                  "task's success check passes, so while it is still running some requirement is unmet, even if your "
                  "observations suggest the task is done: find what is missing and keep trying. A final response "
                  "given while the episode is still running ends it as a failure.")
# Harbor's verifier budget (s): its owner finish runs a held episode on to its step limit first.
VERIFIER_TIMEOUT = {False: 1800, True: 3600}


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
    if spec.get("benchmark_runtime") != RUNTIME_SCHEMA:
        raise ValueError("Prepared images predate the shared task runtime; rerun kinex-eval prepare for this family")
    if not agent_image:
        raise ValueError("Provide a prepared agent image")
    extension = load(benchmark.extension)
    extended = {"extension": benchmark.extension} if extension else {}
    hold = benchmark.environment.get("hold_to_step_limit", False)
    supplement = benchmark.environment.get("supplement")
    final_response = (ANNOUNCED_STOP if benchmark.environment.get("announce_stop_on_success") and not hold
                      else FINAL_RESPONSE[hold])
    backend = BACKENDS[benchmark.backend]
    is_handson = benchmark.protocol.version == handson.PROTOCOL
    verifier_timeout = 10800 if is_handson else VERIFIER_TIMEOUT[hold]
    tasks = []
    sessions = []
    for task, source_path in selected:
        if is_handson:
            # One reusable, single-episode Harbor task. Only the owner learns
            # which candidate occupies this trial after earlier resets.
            evaluation = handson.plan(benchmark.protocol, task["id"])
            sessions.append((task, source_path, [{"seed": None, "native_task": evaluation["task"],
                                                  "evaluation": evaluation}], ""))
            continue
        plan = episode_plan(benchmark, task, natives)
        if benchmark.protocol.version == ROBODOJO:
            for episode in plan:
                evaluation = episode["evaluation"]
                suffix = f"{'-random' * (evaluation['variant'] == 'random')}-layout-{evaluation['layout_id']}"
                sessions.append((task, source_path, [episode], suffix))
        elif benchmark.protocol.version == "independent-evaluation-v1":
            for episode in plan:
                sessions.append((task, source_path, [episode], f"-seed-{episode['seed']}"))
        else:
            sessions.append((task, source_path, plan, ""))
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".generate-", dir=out.parent) as temporary:
        root = Path(temporary)
        if benchmark.protocol.version == ROBODOJO:
            write_json(root / "layout-manifest.json", {
                "schema": "kinex-eval/native-layouts/1",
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
            seeds = [] if is_handson else [item["seed"] for item in plan]
            # Each episode's step limit is its catalog task's in kinex-sim, upstream's evaluation horizon.
            limits = {step_limit(natives[item.get("launch_task", task["id"])]) for item in plan}
            if len(limits) != 1:
                raise ValueError(f"{task['id']}'s episodes have different kinex-sim step limits")
            maximum = limits.pop() + benchmark.environment.get("extra_steps", 0)
            # Kinex stops at the protocol deadline; allow only accounting/export
            # cleanup before Harbor's hard cancellation of a RoboDojo session.
            agent_timeout = benchmark.protocol.safety_timeout_sec + (
                60 if benchmark.protocol.version == ROBODOJO else 0)
            for index, planned in enumerate(plan, 1):
                episode = f"episode_{index:02d}"
                episodes.append({"task": task, **planned,
                                 "max_steps": maximum, "provider": "kinex-sim",
                                 **{key: benchmark.environment[key]
                                    for key in ("scene", "configuration", "hold_to_step_limit")
                                    if benchmark.environment.get(key)},
                                 **({"source_identities": spec["source_identities"]}
                                    if "source_identities" in spec else {})})
                step = directory / "steps" / episode
                (step / "workdir").mkdir(parents=True)
                (step / "tests").mkdir()
                # The supplement stays outside the goal, which a run's native instruction, often one without a full
                # stop, replaces.
                goal = "\n\n".join(filter(None, (task["instruction"], supplement)))
                instruction = TEMPLATE.substitute(goal=goal, final_response=final_response)
                if benchmark.protocol.previous_episode_feedback and index > 1:
                    instruction += ("\n## Previous episode feedback\n\n"
                        "Before acting, read the owner-verified result at "
                        f"`/run/kinex-eval/public/{episode}/previous-result.json`. "
                        "It describes the previous attempt, not the current scene. "
                        "Reconcile retained claims with that result; do not infer a physical "
                        "failure cause from a failed native verdict alone.\n")
                instruction = MARKER + instruction
                language = {"bindings": benchmark.protocol.instruction_bindings.get(task["id"], {}),
                            "prompt": instruction, "self_contained": True}
                if policy == "launch":
                    # Each run chooses: the reviewed goal, bound to the scene, or the native instruction.
                    episodes[-1]["instruction_templates"] = {"catalog": {"policy": catalog_policy, **language},
                                                             "native": {"policy": "native", **language}}
                else:
                    episodes[-1]["instruction_template"] = {"policy": policy, **language}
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
                **({"closed_book": True} if benchmark.environment.get("closed_book") else {}),
                **({"announce_stop_on_success": True} if final_response == ANNOUNCED_STOP else {}),
                **({"evaluation_source": benchmark.protocol.evaluation["source"]}
                   if benchmark.protocol.version == ROBODOJO else {}),
                **extended,
            }
            if is_handson:
                protocol["max_model_calls_per_trial"] = benchmark.protocol.evaluation.get("max_model_calls_per_trial")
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
timeout_sec = {verifier_timeout}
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
                toml += f'[steps.verifier]\nuser = "root"\ntimeout_sec = {verifier_timeout}\n'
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
                        # KINEX_EVAL_SIM: a run's kinex-sim options (kinex-eval run --sim-KEY VALUE), for the owner.
                        "environment": {**spec.get("environment", {}), "PYTHONPATH": "/opt/benchmark",
                                        "PYTHONDONTWRITEBYTECODE": "1", "KINEX_EVAL_SIM": "${KINEX_EVAL_SIM:-}",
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
            if is_handson:
                compose["services"]["sim"]["volumes"].append({
                    "type": "bind", "source": "${KINEX_EVAL_HANDSON:?use kinex-eval run}",
                    "target": str(handson.OWNER), "bind": {"create_host_path": False}})
            if assets := spec.get("asset_directory"):
                compose["services"]["sim"]["volumes"].append(asset_mount(assets, benchmark.backend))
            if benchmark.protocol.memory_retention == "reset":
                write_json(env / "workspace-ownership.json", {
                    "schema": "kinex-eval/generated-workspace/1", "path": "/workspace"})
                compose["services"]["main"]["volumes"].append(
                    "./workspace-ownership.json:/etc/kinex-eval/generated-workspace.json:ro")
            if benchmark.environment.get("closed_book"):
                main, proxy = compose["services"]["main"], f"http://egress:{EGRESS_PORT}"
                main["environment"].update({"KINEX_EVAL_CLOSED_BOOK": "1", "HTTPS_PROXY": proxy, "HTTP_PROXY": proxy,
                                            "NO_PROXY": "localhost,127.0.0.1,::1"})
                main["depends_on"]["egress"] = {"condition": "service_healthy"}
                python = "/opt/agent-python/bin/python"
                compose["services"]["egress"] = {
                    "image": agent_image, "pull_policy": "never", "user": "0:0",
                    "command": [python, "-m", "kinex_eval.task_harness.egress"],
                    "environment": {EGRESS_VARIABLE: EGRESS_HOSTS}, "networks": ["default", "egress"],
                    "security_opt": ["no-new-privileges:true"],
                    # An agent image prepared before the proxy existed fails here, not in the session.
                    "healthcheck": {"test": ["CMD", python, "-c", "import socket; socket.create_connection("
                                                                  f"('127.0.0.1', {EGRESS_PORT}), 2)"],
                                    "interval": "2s", "timeout": "5s", "retries": 15}}
                compose["networks"] = {"default": {"internal": True},
                                       "egress": {"external": True, "name": EGRESS_NETWORK}}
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
