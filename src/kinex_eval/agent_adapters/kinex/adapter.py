"""Independent Kinex adapter for Harbor's normal multi-step execution."""

import contextlib
import copy
import json
import shlex
import uuid
from pathlib import Path

from harbor.agents.base import BaseAgent

from kinex_eval.agent_adapters.request_policy import request_policy
from kinex_eval.usage import populate_usage, require_complete_usage

from .auth import subscription_auth
from .instructions import adapt_instruction
from .trace import trajectory

HOST_PATHS = ("KINEX_AUTH_JSON_PATH", "KINEX_DATA_DIR", "XDG_DATA_HOME", "PI_CODING_AGENT_DIR")


class KinexAgent(BaseAgent):
    def __init__(self, logs_dir, model_name=None, *, host="pi", capture_initial_request=False, effort=None, reasoning_effort=None, models=None,
                 subscription=False, service_tier=None, max_steps=None, pricing=None,
                 usage_accounting="reported-responses",
                 episode_timeout_sec=None, max_model_calls_per_trial=None, **kwargs):
        super().__init__(logs_dir=logs_dir, model_name=model_name, **kwargs)
        # Host paths that locate the Codex login. Harbor overlays an agent's env on every container command, where
        # they would replace the episode's own data directory, so they serve only to read the login.
        self._host_env = {key: self._extra_env.pop(key) for key in HOST_PATHS if key in self._extra_env}
        if not model_name:
            raise ValueError("Kinex requires an explicit model")
        if host not in ("pi", "codex", "claude", "antigravity"):
            raise ValueError("Unsupported Kinex host")
        self.host = host
        self.capture_initial_request = capture_initial_request
        self.revision = None
        self.installation = {}
        if effort is not None and reasoning_effort is not None and effort != reasoning_effort:
            raise ValueError("effort and reasoning_effort must agree")
        if max_steps is not None:
            raise ValueError("Kinex has no model-loop cap; use the task safety timeout")
        self.effort = effort if effort is not None else reasoning_effort
        self.models = models
        self.subscription = subscription
        if service_tier not in (None, "default", "fast", "priority"):
            raise ValueError("Unsupported service tier")
        if service_tier is not None and model_name.split("/", 1)[0] not in {"openai", "openai-codex"}:
            raise ValueError("service_tier requires an openai model")
        self.service_tier = service_tier
        from kinex_eval.pricing import validate_pricing

        self.pricing = (validate_pricing(pricing, model_name,
                                        "priority" if service_tier == "fast" else service_tier)
                        if pricing is not None else None)
        if usage_accounting not in {"reported-responses", "successful-responses"}:
            raise ValueError("Unsupported usage accounting")
        if usage_accounting == "successful-responses" and not self.pricing:
            raise ValueError("Successful-response accounting requires pricing")
        self.usage_accounting = usage_accounting
        if episode_timeout_sec is not None and (type(episode_timeout_sec) is not int or episode_timeout_sec <= 0):
            raise ValueError("episode_timeout_sec must be a positive integer")
        if max_model_calls_per_trial is not None and (
                type(max_model_calls_per_trial) is not int or max_model_calls_per_trial < 1):
            raise ValueError("max_model_calls_per_trial must be a positive integer")
        self.max_model_calls_per_trial = max_model_calls_per_trial
        self.episode_timeout_sec = episode_timeout_sec
        self._auth_cache = {}
        if subscription and not model_name.startswith("openai-codex/"):
            raise ValueError("Kinex Codex subscription requires an openai-codex model")
        self.runtime = "/opt/kinex"

    def _env_sources(self):
        agent, *rest = super()._env_sources()
        return (agent, self._host_env, *rest)

    @staticmethod
    def name():
        return "kinex"

    def version(self):
        return self.revision

    def _get_session_dir(self):
        return self.logs_dir

    def _convert_events_to_trajectory(self, session_dir):
        if self.host != "pi":
            return None
        return trajectory(session_dir, self.model_name, self.revision,
                          successful_only=self.usage_accounting == "successful-responses")

    def populate_context_post_run(self, context):
        if self.host != "pi":
            return None
        return populate_usage(self, context)

    async def setup(self, environment):
        result = await environment.exec(f"cat {self.runtime}/installation.json", timeout_sec=30)
        if result.return_code:
            raise RuntimeError("Kinex is not installed in the development image; rerun kinex-eval prepare")
        self.installation = json.loads(result.stdout)
        self.revision = self.installation["revision"]
        await self._setup_workspace(environment)

    async def _setup_workspace(self, environment):
        """Kinex-only hook: project the default workspace and instruction in place."""
        result = await environment.exec(
            "/opt/agent-python/bin/python -m kinex_eval.agent_adapters.kinex.workspace",
            cwd="/workspace", timeout_sec=120,
        )
        if result.return_code:
            raise RuntimeError(result.stderr or result.stdout or "Kinex workspace setup failed")

    async def run(self, instruction, environment, context):
        from kinex_eval.agent_adapters.instructions import agent_instruction

        instruction = await agent_instruction(instruction, environment)
        # Harbor's per-step setup restores the default files after agent setup.
        # Apply our hook again before each episode, using its fresh connection.
        await self._setup_workspace(environment)
        run_id = uuid.uuid4().hex
        output = str(self.environment_logs_dir)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        local = self.logs_dir / "instruction.txt"
        local.write_text(adapt_instruction(instruction))
        remote = f"/tmp/kinex-{run_id}.txt"
        await environment.upload_file(local, remote)
        launcher = f"/tmp/kinex-{run_id}.mjs"
        remote_config = f"/tmp/kinex-{run_id}.json"
        python = self.installation.get("runtime") == "python"
        if self.host != "pi":
            if not python:
                raise ValueError("Native host selection requires Python Kinex")
            from .native import run_native
            return await run_native(self, environment, context, remote, output, run_id)
        await environment.upload_file(Path(__file__).with_name("run.mjs"), launcher)
        command = ["node", launcher, self.runtime, remote_config, remote]
        from kinex_eval.providers import kinex_key

        key = kinex_key(self.model_name.split("/", 1)[0])
        credentials = {key: value} if key and (value := self._get_env(key)) else {}
        endpoint = {"openai": "OPENAI_BASE_URL", "anthropic": "ANTHROPIC_BASE_URL",
                    "moonshotai": "MOONSHOT_BASE_URL", "moonshotai-cn": "MOONSHOT_CN_BASE_URL"}.get(
                        self.model_name.split("/", 1)[0])
        if endpoint and (value := self._get_env(endpoint)):
            credentials[endpoint] = value
        variables = {**credentials, **self._extra_env,
                     "KINEX_CONFIG_DIR": f"/tmp/kinex-{run_id}/config",
                     "KINEX_DATA_DIR": f"/tmp/kinex-{run_id}/data",
                     "KINEX_EVAL_PROVIDER_AUDIT": f"/tmp/kinex-{run_id}/data/provider-requests.jsonl",
                     "PATH": "/opt/kinex/bin:/opt/agent-python/bin:/usr/local/bin:/usr/bin:/bin",
                     "UV_PYTHON_DOWNLOADS": "never",
                     "UV_PYTHON": "/opt/agent-python/bin/python",
                     "PYTHONPATH": "/opt/agent-python/lib/python3.12/site-packages"}
        if self.subscription:
            for variable in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE"):
                variables[variable] = ""
            variables.pop("KINEX_AUTH_JSON_PATH", None)
        tier = "priority" if self.service_tier == "fast" else self.service_tier
        context.metadata = {"host": self.host, "kinex_revision": self.revision, "fresh_session": True,
                            "usage_source": "Pi native session", "effort": self.effort,
                            "service_tier": tier, "max_steps": None,
                            "model_recording": False, "compaction": "native"}
        (self.logs_dir / "effective-model.json").write_text(json.dumps({
            "capture_initial_request": self.capture_initial_request,
            "host": self.host, "kinex_revision": self.revision, "kinex_version": self.installation.get("version"),
            "kinex_source": self.installation.get("source"),
            "model": self.model_name, "effort": self.effort, "service_tier": tier,
            "fresh_session": True, "max_steps": None,
            "model_recording": False, "compaction": "native",
            "pricing": self.pricing,
            **request_policy(),
            "usage_accounting": self.usage_accounting,
            "episode_timeout_sec": self.episode_timeout_sec,
            "max_model_calls_per_trial": self.max_model_calls_per_trial,
        }, indent=2))
        await environment.upload_file(self.logs_dir / "effective-model.json", remote_config)
        inputs = [remote, launcher, remote_config]
        try:
            provider = self.model_name.split("/", 1)[0]
            models = copy.deepcopy(self.models or {"providers": {}})
            if endpoint and credentials.get(endpoint):
                models["providers"].setdefault(provider, {})["baseUrl"] = credentials[endpoint]
            if models["providers"]:
                directory = variables.get("PI_CODING_AGENT_DIR", variables["KINEX_CONFIG_DIR"] + "/agent")
                result = await environment.exec(f"mkdir -p {directory}", timeout_sec=10)
                if result.return_code:
                    raise RuntimeError("Cannot create Kinex configuration directory")
                config = self.logs_dir / "models.json"
                config.write_text(json.dumps(models))
                await environment.upload_file(config, directory + "/models.json")
                inputs.append(directory + "/models.json")
            auth = (subscription_auth(self._get_env, self._auth_cache)
                    if self.subscription else contextlib.nullcontext())
            with auth as local_auth:
                remote_auth = variables["KINEX_DATA_DIR"] + "/agent/auth.json"
                if local_auth:
                    result = await environment.exec(
                        f"mkdir -p -m 700 {variables['KINEX_DATA_DIR']}/agent", timeout_sec=10)
                    if result.return_code:
                        raise RuntimeError("Cannot create Kinex credentials directory")
                    await environment.upload_file(local_auth, remote_auth)
                    inputs.append(remote_auth)
                # Docker copies uploads as root and preserves the host's file modes.
                # A private host umask must still allow the episode's user to read them.
                owner = getattr(environment, "default_user", None)
                if owner is not None or local_auth:
                    paths = shlex.join(inputs)
                    protection = f"chmod 600 {paths}"
                    if owner is not None:
                        protection = f"chown {shlex.quote(str(owner))} {paths} && " + protection
                    result = await environment.exec(protection, user="root", timeout_sec=10)
                    if result.return_code:
                        raise RuntimeError("Cannot protect the Kinex launcher inputs")
                try:
                    result = await environment.exec(
                        f'{shlex.join(command)} '
                        f"> {shlex.quote(output + '/kinex.log')} 2>&1",
                        cwd="/workspace", env=variables,
                    )
                finally:
                    if local_auth:
                        await environment.download_file(remote_auth, local_auth)
            if result.return_code:
                raise RuntimeError(f"Kinex exited {result.return_code}; inspect kinex.log")
        finally:
            # Harbor also collects the native log directory on cancellation.
            receipt = {"complete": False}
            with contextlib.suppress(Exception):
                exported = await environment.exec(
                    f"/opt/agent-python/bin/python -m kinex_eval.agent_adapters.kinex.trace "
                    f"{shlex.quote(variables['KINEX_DATA_DIR'])} {shlex.quote(output)} "
                    f"2>> {shlex.quote(output + '/kinex.log')}",
                    cwd="/workspace", env=variables, timeout_sec=30,
                )
                if exported.return_code:
                    raise RuntimeError("Kinex trace export failed; inspect kinex.log")
                await environment.download_file(output + "/session.jsonl", self.logs_dir / "session.jsonl")
                await environment.download_file(output + "/trace.json", self.logs_dir / "trace.json")
                await environment.download_file(output + "/provider-requests.jsonl",
                                                self.logs_dir / "provider-requests.jsonl")
                # Kinex sets identity metadata before running, so Harbor's
                # empty-context hook does not call post-run population for us.
                values = self.populate_context_post_run(context)
                context.metadata["usage_source"] = values["source"]
                receipt = {"complete": True, "trace": "trace.json", "native": "session.jsonl",
                           "provider_audit": "provider-requests.jsonl"}
            (self.logs_dir / "session-export.json").write_text(json.dumps(receipt))
            if receipt["complete"]:
                with contextlib.suppress(Exception):
                    await environment.exec(
                        f"rm -rf /tmp/kinex-{run_id} {remote} {launcher} {remote_config}", timeout_sec=10)
        if not receipt["complete"]:
            raise RuntimeError("Kinex session collection failed; temporary session data was retained")
        if self.usage_accounting == "successful-responses":
            require_complete_usage(values)
            if self.pricing and not values["cost"]["complete"]:
                raise RuntimeError("Request costs are incomplete; rerun this session")
