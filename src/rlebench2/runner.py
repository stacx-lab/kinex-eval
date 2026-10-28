"""Build an explicit Harbor job; Harbor owns scheduling, retries, and cleanup."""

import importlib
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from .agent_adapters.request_policy import configure as configure_request_policy
from .io import read_json
from .providers import resolve
from .tasksets import discover


def job_config(taskset, *, agent, model, gpu, jobs, name,
               agent_config=None, identifiers=None, endpoint=None, concurrency=1,
               reasoning_effort=None, service_tier=None):
    from harbor.agents.installed.acp_registry import is_acp_registry_shorthand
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
        if set(identifiers) - {t["id"] for t in tasks}:
            raise ValueError("Selected task IDs are absent from the generated set")
        tasks = [t for t in tasks if t["id"] in identifiers]
    options = read_json(agent_config) if agent_config else {}
    if not isinstance(options, dict):
        raise ValueError("Agent configuration must be a JSON object of Harbor kwargs")
    resolved = resolve(agent, model, endpoint)
    if reasoning_effort is not None:
        options["reasoning_effort"] = reasoning_effort
        if resolved.agent == "rlebench2.agent_adapters.kinex.adapter:KinexAgent":
            options.pop("effort", None)
    if service_tier is not None:
        if (service_tier not in {"default", "priority"}
                or resolved.endpoint not in {"openai/api", "openai/codex"}):
            raise ValueError("--service-tier requires a Codex or Kinex OpenAI endpoint")
        if resolved.agent == "codex":
            native = options.get("config", {})
            if not isinstance(native, dict) or not isinstance(native.get("features", {}), dict):
                raise ValueError("Codex config and config.features must be JSON objects")
            options["config"] = {**native, "service_tier": service_tier,
                                 "features": {**native.get("features", {}),
                                              "fast_mode": service_tier == "priority"}}
        elif resolved.agent == "rlebench2.agent_adapters.kinex.adapter:KinexAgent":
            options["service_tier"] = service_tier
        else:
            raise ValueError("--service-tier is supported only by Codex and Kinex")
    name_or_path = resolved.agent
    if name_or_path == "claude-code":
        name_or_path = "rlebench2.agent_adapters.claude_code:ClaudeCodeAgent"
    options = configure_request_policy(name_or_path, {**resolved.kwargs, **options},
                                       base_url=resolved.env.get("OPENAI_BASE_URL"))
    if any("instruction_template" in spec for task in tasks
           if (Path(task["path"]) / "tests/protocol.json").is_file()
           for spec in read_json(Path(task["path"]) / "tests/protocol.json").get("episode_specs", [])):
        if name_or_path == "codex":
            name_or_path = "rlebench2.agent_adapters.codex:CodexAgent"
        elif name_or_path not in {"rlebench2.agent_adapters.kinex.adapter:KinexAgent",
                                  "rlebench2.agent_adapters.claude_code:ClaudeCodeAgent"}:
            supported = False
            if ":" in name_or_path:
                module, adapter_name = name_or_path.rsplit(":", 1)
                try:
                    adapter = getattr(importlib.import_module(module), adapter_name)
                except (ModuleNotFoundError, AttributeError) as error:
                    raise ValueError("Episode instruction templates require a compatible agent adapter") from error
                supported = getattr(adapter, "SUPPORTS_EPISODE_INSTRUCTIONS", False) is True
            if not supported:
                raise ValueError("Episode instruction templates require a compatible agent adapter")
    custom = ":" in name_or_path and not is_acp_registry_shorthand(name_or_path)
    # Harbor supplies extra_env from AgentConfig.env. Leaving it in kwargs
    # passes the constructor argument twice, before the agent can start.
    agent_env = {**options.pop("extra_env", {}), **resolved.env}
    configured = {"import_path" if custom else "name": name_or_path,
                  "model_name": resolved.model, "kwargs": options,
                  "env": agent_env, "resume_trajectory": False}
    data = {"job_name": name, "jobs_dir": str(Path(jobs).resolve()),
            "tasks": [{"path": t["path"]} for t in tasks],
            "agents": [configured], "n_attempts": 1, "n_concurrent_trials": concurrency,
            "retry": {"max_retries": 0}, "environment": {"type": "docker"}}
    validated = JobConfig.model_validate(data)
    env = {**resolved.host_env, "RLEBENCH_GPU": str(gpu)}
    # Credentials are already host-variable references; retain literal auth switches.
    return validated.model_dump(mode="json", exclude_none=True,
                                context={"redact_sensitive_env": False}), env, resolved.unsets


def run(taskset, *, dry_run=False, extra=(), devices=None, **kwargs):
    config, variables, unsets = job_config(taskset, **kwargs)
    selected = devices or [f"cuda:{variables['RLEBENCH_GPU']}"]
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
    plans = []
    for index, device in enumerate(selected):
        tasks = config["tasks"][index::len(selected)]
        if not tasks:
            continue
        shard = {**config, "tasks": tasks}
        if device != "cpu":
            shard["n_concurrent_trials"] = 1
        if len(selected) > 1:
            shard["job_name"] += "-" + device.replace(":", "")
        plans.append((shard, {**variables, "RLEBENCH_GPU": "" if device == "cpu" else device[5:]}))
    if dry_run:
        previews = [_launch(config, env, unsets, extra, dry_run=True) for config, env in plans]
        return previews[0] if len(previews) == 1 else {"runs": previews}
    for config, _ in plans:
        if (Path(config["jobs_dir"]) / config["job_name"]).exists():
            raise ValueError("Job exists; choose another name to preserve its evidence")
    with ThreadPoolExecutor(max_workers=len(plans)) as pool:
        results = list(pool.map(lambda plan: _launch(*plan, unsets, extra), plans))
    return results[0] if len(results) == 1 else {
        "returncode": next((r["returncode"] for r in results if r["returncode"]), 0), "runs": results}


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
        environment = {key: value for key, value in os.environ.items() if key not in unsets}
        result = subprocess.run([*command, str(path), *extra], env={**environment, **variables})
    return {"returncode": result.returncode, "jobs": str(output / config["job_name"])}
