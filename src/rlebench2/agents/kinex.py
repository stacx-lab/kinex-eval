"""Independent Kinex adapter for Harbor's normal multi-step execution."""

import contextlib
import json
import shlex
import uuid

from harbor.agents.base import BaseAgent

from .kinex_auth import subscription_auth
from .kinex_instructions import adapt_instruction


def usage(trace):
    values = [m["usage"] for m in trace.get("messages", []) if m.get("usage")]
    return {"n_input_tokens": sum(v["inputTokens"] for v in values) if values else None,
            "n_output_tokens": sum(v["outputTokens"] for v in values) if values else None,
            "cost_usd": None}


class KinexAgent(BaseAgent):
    def __init__(self, logs_dir, model_name=None, *, effort=None, reasoning_effort=None, models=None,
                 subscription=False, service_tier=None, max_steps=None, **kwargs):
        super().__init__(logs_dir=logs_dir, model_name=model_name, **kwargs)
        if not model_name:
            raise ValueError("Kinex requires an explicit model")
        self.identity = None
        if effort is not None and reasoning_effort is not None and effort != reasoning_effort:
            raise ValueError("effort and reasoning_effort must agree")
        if max_steps is not None:
            raise ValueError("Kinex has no model-loop cap; use the task safety timeout")
        self.effort = effort if effort is not None else reasoning_effort
        self.models = models
        self.subscription = subscription
        if service_tier not in (None, "default", "fast", "priority"):
            raise ValueError("Unsupported service tier")
        if service_tier is not None and not model_name.startswith("openai/"):
            raise ValueError("service_tier requires an openai model")
        self.service_tier = service_tier
        self._auth_cache = {}
        if subscription and not model_name.startswith("openai/"):
            raise ValueError("Kinex Codex subscription requires an openai model")
        self.runtime = "/opt/kinex"

    @staticmethod
    def name():
        return "kinex"

    def version(self):
        return self.identity

    async def setup(self, environment):
        result = await environment.exec(f"cat {self.runtime}/installation.json", timeout_sec=30)
        if result.return_code:
            raise RuntimeError("Kinex is not installed in the development image; rerun rlebench prepare")
        self.identity = json.loads(result.stdout)["identity"]
        await self._setup_workspace(environment)

    async def _setup_workspace(self, environment):
        """Kinex-only hook: project the default workspace and instruction in place."""
        result = await environment.exec(
            "/opt/agent-python/bin/python -m rlebench2.agents.kinex_workspace",
            cwd="/workspace", timeout_sec=120,
        )
        if result.return_code:
            raise RuntimeError(result.stderr or result.stdout or "Kinex workspace setup failed")

    async def run(self, instruction, environment, context):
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
        command = ["kinex", "run", "--auto", "--model", self.model_name]
        if self.effort is not None:
            command += ["--effort", self.effort]
        key = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY",
               "moonshot": "MOONSHOT_API_KEY", "moonshot-cn": "MOONSHOT_CN_API_KEY"}.get(
                   self.model_name.split("/", 1)[0])
        credentials = {key: value} if key and (value := self._get_env(key)) else {}
        endpoint = {"openai": "OPENAI_BASE_URL", "anthropic": "ANTHROPIC_BASE_URL",
                    "moonshot": "MOONSHOT_BASE_URL", "moonshot-cn": "MOONSHOT_CN_BASE_URL"}.get(
                        self.model_name.split("/", 1)[0])
        if endpoint and (value := self._get_env(endpoint)):
            credentials[endpoint] = value
        variables = {**credentials, **self._extra_env,
                     "KINEX_CONFIG_DIR": f"/tmp/kinex-{run_id}/config",
                     "KINEX_DATA_DIR": f"/tmp/kinex-{run_id}/data",
                     "PATH": "/opt/kinex/bin:/opt/agent-python/bin:/usr/local/bin:/usr/bin:/bin",
                     "UV_PYTHON_DOWNLOADS": "never",
                     "UV_PYTHON": "/opt/agent-python/bin/python",
                     "PYTHONPATH": "/opt/agent-python/lib/python3.12/site-packages"}
        if self.subscription:
            for variable in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE"):
                variables[variable] = ""
            variables.pop("KINEX_AUTH_JSON_PATH", None)
        if self.service_tier:
            variables["KINEX_OPENAI_SERVICE_TIER"] = self.service_tier
        tier = variables.get("KINEX_OPENAI_SERVICE_TIER") or None
        variables["KINEX_PROVIDER_AUDIT"] = output + "/provider-requests.jsonl"
        context.metadata = {"kinex_identity": self.identity, "fresh_session": True,
                            "usage_source": "kinex native messages", "effort": self.effort,
                            "service_tier": tier, "max_steps": None,
                            "model_recording": False, "compaction": "native"}
        (self.logs_dir / "effective-model.json").write_text(json.dumps({
            "model": self.model_name, "effort": self.effort, "service_tier": tier,
            "fresh_session": True, "max_steps": None,
            "model_recording": False, "compaction": "native",
        }, indent=2))
        try:
            if self.models is not None:
                directory = variables["KINEX_CONFIG_DIR"]
                result = await environment.exec(f"mkdir -p {directory}", timeout_sec=10)
                if result.return_code:
                    raise RuntimeError("Cannot create Kinex configuration directory")
                config = self.logs_dir / "kinex.json"
                config.write_text(json.dumps({"models": self.models}))
                await environment.upload_file(config, directory + "/kinex.json")
            auth = (subscription_auth(self._get_env, self._auth_cache)
                    if self.subscription else contextlib.nullcontext())
            with auth as local_auth:
                remote_auth = variables["KINEX_DATA_DIR"] + "/auth.json"
                if local_auth:
                    result = await environment.exec(
                        f"mkdir -p -m 700 {variables['KINEX_DATA_DIR']}", timeout_sec=10)
                    if result.return_code:
                        raise RuntimeError("Cannot create Kinex credentials directory")
                    await environment.upload_file(local_auth, remote_auth)
                    owner = getattr(environment, "default_user", None)
                    protection = f"chmod 600 {remote_auth}"
                    if owner is not None:
                        protection = f"chown {shlex.quote(str(owner))} {remote_auth} && " + protection
                    result = await environment.exec(protection, user="root", timeout_sec=10)
                    if result.return_code:
                        raise RuntimeError("Cannot protect Kinex credentials file")
                try:
                    result = await environment.exec(
                        f'{shlex.join(command)} -- "$(cat {shlex.quote(remote)})" '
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
                    f"kinex export > {shlex.quote(output + '/trace.json')} "
                    f"2>> {shlex.quote(output + '/kinex.log')}",
                    cwd="/workspace", env=variables, timeout_sec=30,
                )
                if exported.return_code:
                    raise RuntimeError("Kinex trace export failed; inspect kinex.log")
                await environment.download_file(output + "/trace.json", self.logs_dir / "trace.json")
                receipt = {"complete": True, "trace": "trace.json"}
                for key, value in usage(json.loads((self.logs_dir / "trace.json").read_text())).items():
                    setattr(context, key, value)
            (self.logs_dir / "session-export.json").write_text(json.dumps(receipt))
            with contextlib.suppress(Exception):
                await environment.exec(f"rm -rf /tmp/kinex-{run_id} {remote}", timeout_sec=10)
