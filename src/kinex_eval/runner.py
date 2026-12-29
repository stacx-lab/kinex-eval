"""Build an explicit Harbor job; Harbor owns scheduling, retries, and cleanup."""

import itertools
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue
from threading import Event

import yaml

from .io import read_json, write_json
from .providers import AGENT, Resolved, resolve
from .task_harness.handson import PROTOCOL as HANDSON
from .task_harness.robodojo import PROTOCOL as ROBODOJO
from .tasksets import discover


def job_config(taskset, **kwargs):
    return _job_config(taskset, **kwargs)[:3]


def _job_config(taskset, *, model, gpu, jobs, name,
               agent_config=None, identifiers=None, endpoint=None, concurrency=1,
               reasoning_effort=None, service_tier=None, host=None):
    from harbor.models.job.config import JobConfig

    targets = taskset if isinstance(taskset, (list, tuple)) else [taskset]
    tasks = []
    for target in targets:
        target = Path(target).resolve()
        for task in discover(target):
            path = target / task["path"]
            if not any(t["path"] == str(path) for t in tasks):
                tasks.append({**task, "path": str(path)})
    if identifiers:
        if set(identifiers) - {identifier for t in tasks for identifier in (t["id"], t.get("base_id"))}:
            raise ValueError("Selected task IDs are absent from the generated set")
        tasks = [t for t in tasks if t["id"] in identifiers or t.get("base_id") in identifiers]
    options = read_json(agent_config) if agent_config else {}
    if not isinstance(options, dict):
        raise ValueError("Agent configuration must be a JSON object of Harbor kwargs")
    if host is not None:
        options["host"] = host
    host = options.get("host", "pi")
    if host not in ("pi", "codex", "claude", "antigravity"):
        raise ValueError("Unsupported Kinex host")
    if host == "antigravity":
        if endpoint or not model.startswith("google/"):
            raise ValueError("Use google/MODEL without -e for Antigravity's own login")
        resolved = Resolved(model)
    elif host == "claude" and endpoint == "anthropic/claude":
        if not model.startswith("anthropic/"):
            raise ValueError("Use anthropic/MODEL for the Claude Code login")
        resolved = Resolved(model, endpoint, kwargs={"subscription": True})
    else:
        resolved = resolve(model, endpoint)
    if host == "codex" and resolved.endpoint not in {"openai/api", "openai/codex"}:
        raise ValueError("Codex requires an OpenAI endpoint")
    if host == "claude" and resolved.endpoint not in {"anthropic/api", "anthropic/claude"}:
        raise ValueError("Claude Code requires an Anthropic endpoint")
    if host != "pi" and (service_tier or options.get("service_tier") or options.get("models")):
        raise ValueError("Pi service tier and custom model registries require --host pi")
    if reasoning_effort is not None:
        options["reasoning_effort"] = reasoning_effort
        options.pop("effort", None)
    if service_tier is not None:
        if (service_tier not in {"default", "priority"}
                or resolved.endpoint not in {"openai/api", "openai/codex"}):
            raise ValueError("--service-tier requires an OpenAI endpoint")
        options["service_tier"] = service_tier
    options = {**resolved.kwargs, **options}
    protocols = [read_json(path) if path.is_file() else {} for task in tasks
                 for path in [Path(task["path"]) / "tests/protocol.json"]]
    if any(protocol.get("version") == HANDSON for protocol in protocols):
        if any(protocol.get("version") != HANDSON for protocol in protocols):
            raise ValueError("Run HandsOn separately from other protocols")
    if options.get("pricing") is not None:
        from .pricing import validate_pricing

        validate_pricing(options["pricing"], resolved.model, options.get("service_tier"))
    if any(protocol.get("version") == ROBODOJO for protocol in protocols):
        if any(protocol.get("version") != ROBODOJO for protocol in protocols):
            raise ValueError("Run task04 separately from other protocols")
        if any(protocol.get("episodes") != 1 for protocol in protocols):
            raise ValueError("Regenerate task04 as independent single-episode trials")
        timeouts = {protocol["safety_timeout_sec"] for protocol in protocols}
        if len(timeouts) != 1:
            raise ValueError("task04 episodes must share one wall-time budget")
        options["episode_timeout_sec"] = timeouts.pop()
        if host == "pi":
            options["usage_accounting"] = "successful-responses"
    # Harbor supplies extra_env from AgentConfig.env. Leaving it in kwargs
    # passes the constructor argument twice, before the agent can start.
    agent_env = {**options.pop("extra_env", {}), **resolved.env}
    configured = {"import_path": AGENT, "model_name": resolved.model, "kwargs": options,
                  "env": agent_env, "resume_trajectory": False}
    data = {"job_name": name, "jobs_dir": str(Path(jobs).resolve()),
            "tasks": [{"path": t["path"]} for t in tasks],
            "agents": [configured], "n_attempts": 1, "n_concurrent_trials": concurrency,
            "retry": {"max_retries": 0}, "environment": {"type": "docker"}}
    validated = JobConfig.model_validate(data)
    env = {"KINEX_EVAL_GPU": str(gpu)}
    # Credentials are already host-variable references; retain literal auth switches.
    return validated.model_dump(mode="json", exclude_none=True,
                                context={"redact_sensitive_env": False}), env, resolved.unsets, protocols


def run(taskset, *, dry_run=False, extra=(), devices=None, sim=None, **kwargs):
    """sim: the run's kinex-sim options, {key: [values]} (kinex-eval run --sim-KEY VALUE...), passed through to
    kinex-sim by the episode's owner. Several values of a key run every combination, each as its own job."""
    combinations = [dict(zip(sim, values)) for values in itertools.product(*sim.values())] if sim else [{}]
    if len(combinations) > 1:
        results = [run(taskset, dry_run=dry_run, extra=extra, devices=devices,
                       sim={key: [value] for key, value in combination.items()},
                       **{**kwargs, "name": kwargs["name"] + "".join(
                           f"-{key.replace('_', '-')}-{value}" for key, value in combination.items()
                           if len(sim[key]) > 1)})
                   for combination in combinations]
        if dry_run:
            return {"runs": results}
        return {"returncode": next((r["returncode"] for r in results if r["returncode"]), 0), "runs": results}
    config, variables, unsets, protocols = _job_config(taskset, **kwargs)
    if not dry_run:
        from .agent_adapters.kinex.native import check_login

        options = config["agents"][0]["kwargs"]
        check_login(options.get("host", "pi"), options.get("subscription", False))
    if combinations[0]:
        variables["KINEX_EVAL_SIM"] = json.dumps(combinations[0], sort_keys=True)
    robodojo = bool(protocols and protocols[0].get("version") == ROBODOJO)
    if robodojo and extra:
        raise ValueError("task04 does not accept Harbor overrides; use the frozen protocol settings")
    selected = devices or [f"cuda:{variables['KINEX_EVAL_GPU']}"]
    if len(set(selected)) != len(selected):
        raise ValueError("Duplicate devices")
    for device in selected:
        if device != "cpu" and not (device.startswith("cuda:") and device[5:].isdigit()):
            raise ValueError("Use --device cpu or cuda:N [cuda:M ...]")
    if "cpu" in selected and len(selected) != 1:
        raise ValueError("Use either CPU workers or a CUDA device pool")
    if selected == ["cpu"]:
        for task in config["tasks"]:
            compose = Path(task["path"]) / "environment/docker-compose.yaml"
            if compose.is_file():
                services = yaml.safe_load(compose.read_text()).get("services", {})
                if any(s.get("deploy", {}).get("resources", {}).get("reservations", {}).get("devices")
                       for s in services.values()):
                    raise ValueError(f"{task['path']} requires a GPU; use --device cuda:N")
    slots = config["n_concurrent_trials"]
    if protocols and protocols[0].get("version") == HANDSON:
        from . import handson_run

        if extra:
            raise ValueError("HandsOn does not accept Harbor overrides")
        return handson_run.run(config, protocols, variables, unsets, selected, _launch, dry_run,
                               options=combinations[0])
    if robodojo and (len(selected) > 1 or slots > 1):
        return _episode_pool(config, variables, unsets, extra, selected, slots=slots, dry_run=dry_run)
    plans = []
    for index, device in enumerate(selected):
        tasks = config["tasks"][index::len(selected)]
        if not tasks:
            continue
        shard = {**config, "tasks": tasks}
        if len(selected) > 1:
            shard["job_name"] += "-" + device.replace(":", "")
        plans.append((shard, {**variables, "KINEX_EVAL_GPU": "" if device == "cpu" else device[5:]}))
    if dry_run:
        previews = [_launch(config, env, unsets, extra, dry_run=True) for config, env in plans]
        if robodojo:
            for preview in previews:
                preview["session_recovery"] = {"max_reruns": 3, "fresh_containers": True,
                                               "preserve_failed_sessions": True}
        return previews[0] if len(previews) == 1 else {"runs": previews}
    for config, _ in plans:
        if (Path(config["jobs_dir"]) / config["job_name"]).exists():
            raise ValueError("Job exists; choose another name to preserve its evidence")
    with ThreadPoolExecutor(max_workers=len(plans)) as pool:
        launch = _launch_with_recovery if robodojo else _launch
        results = list(pool.map(lambda plan: launch(*plan, unsets, extra), plans))
    return results[0] if len(results) == 1 else {
        "returncode": next((r["returncode"] for r in results if r["returncode"]), 0), "runs": results}


def _episode_pool(config, variables, unsets, extra, devices, *, slots=1, dry_run=False):
    """Claim independent episodes as workers finish, without fixed GPU shards; each device runs `slots` workers."""
    jobs = [{**config, "tasks": [task], "n_concurrent_trials": 1,
             "job_name": f"{config['job_name']}-episode-{index:04d}"}
            for index, task in enumerate(config["tasks"], 1)]
    if dry_run:
        return {"scheduling": "shared-episode-queue", "devices": devices, "slots_per_device": slots,
                "runs": [_launch(job, {**variables, "KINEX_EVAL_GPU": "<assigned-at-launch>"},
                                 unsets, extra, dry_run=True) for job in jobs],
                "session_recovery": {"max_reruns": 3, "fresh_containers": True,
                                     "preserve_failed_sessions": True}}
    pending, stopped = Queue(), Event()
    for job in jobs:
        if (Path(job["jobs_dir"]) / job["job_name"]).exists():
            raise ValueError("Job exists; choose another name to preserve its evidence")
        pending.put(job)

    def worker(device):
        results = []
        while not stopped.is_set():
            try:
                job = pending.get_nowait()
            except Empty:
                return results
            result = _launch_with_recovery(job, {**variables, "KINEX_EVAL_GPU": device[5:]}, unsets, extra)
            results.append({**result, "device": device})
            if result.get("blocked"):
                stopped.set()
        return results

    workers = [device for device in devices for _ in range(slots)]
    with ThreadPoolExecutor(max_workers=min(len(workers), len(jobs))) as pool:
        results = [result for worker_results in pool.map(worker, workers) for result in worker_results]
    return {"returncode": next((r["returncode"] for r in results if r["returncode"]), 0),
            "runs": results, "pending": [job["tasks"][0] for job in pending.queue]}


def _launch_with_recovery(config, variables, unsets, extra):
    """Rerun incomplete sessions without Harbor's destructive trial retry cleanup."""
    from .robodojo_report import accepted_trial
    from .usage import load_usage

    pending, runs, blocked = list(config["tasks"]), [], None
    receipt = Path(config["jobs_dir"]) / (config["job_name"] + "-recovery.json")
    for attempt in range(4):
        name = config["job_name"] + (f"-retry-{attempt:02d}" if attempt else "")
        result = _launch({**config, "job_name": name, "tasks": pending}, variables, unsets, extra)
        runs.append(result)
        accepted = {accepted_trial(path) for path in Path(result["jobs"]).glob("*/result.json")}
        pending = [task for task in pending if Path(task["path"]).name not in accepted]
        if pending and any((load_usage(directory) or {}).get("authorization_failed")
                           for directory in Path(result["jobs"]).glob("*/steps/*/agent")):
            blocked = "provider_authentication"
        write_json(receipt, {"schema": "kinex-eval/session-recovery/1", "runs": runs,
                            "pending": pending, "complete": not pending, "blocked": blocked,
                            "accounting": "host-reported-usage-in-accepted-sessions"})
        if not pending or blocked:
            break
    return {"returncode": 1 if pending else 0, "runs": runs, "pending": pending,
            "recovery": str(receipt), "blocked": blocked}


def _launch(config, variables, unsets, extra, *, dry_run=False):
    from harbor.utils.env import is_env_template, is_sensitive_env_key

    command = [sys.executable, "-m", "harbor.cli.main", "run", "-c"]
    display = []
    for argument in extra:
        key, separator, value = argument.partition("=")
        display.append(key + "=<redacted>" if separator and is_sensitive_env_key(key)
                       and not is_env_template(value) else argument)
    preview = {"command": [*command, "<resolved-job.json>", *display],
               "environment": variables, "unset_environment": unsets, "job": config}
    if dry_run:
        return preview
    output = Path(config["jobs_dir"])
    output.mkdir(parents=True, exist_ok=True)
    if (output / config["job_name"]).exists():
        raise ValueError("Job exists; choose another name to preserve its evidence")
    with tempfile.TemporaryDirectory(prefix=".job-", dir=output) as temp:
        path = Path(temp) / "job.json"
        path.write_text(json.dumps(config, indent=2))
        # An ambient option from a previous run must never override the selected workspace.
        environment = {key: value for key, value in os.environ.items()
                       if key not in unsets and key != "KINEX_EVAL_SIM"}
        result = subprocess.run([*command, str(path), *extra], env={**environment, **variables})
    return {"returncode": result.returncode, "jobs": str(output / config["job_name"])}
