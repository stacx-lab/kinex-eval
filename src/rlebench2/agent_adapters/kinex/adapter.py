"""Independent Kinex adapter for Harbor's normal multi-step execution."""

import contextlib
import copy
import json
import shlex
import uuid
from pathlib import Path

from harbor.agents.base import BaseAgent

from rlebench2.agent_adapters.request_policy import request_policy
from rlebench2.usage import populate_usage, require_complete_usage

from .. import vertex as vertex_ai
from .auth import subscription_auth
from .instructions import adapt_instruction
from .trace import trajectory

# Gemini models whose Vertex AI API differs from Pi 1.1.0's request: they accept only a discrete thinking level
# (thinkingBudget is rejected) and their VALIDATED function-calling mode rejects some Kinex tool schemas.
# run.mjs rewrites both for these models (see geminiVertexFetch).
GEMINI_VERTEX_COMPAT_MODELS = {"gemini-4-argon"}
# Pi thinking levels to the levels the model accepts (LOW, MEDIUM, HIGH, MAX; MINIMAL is rejected).
GOOGLE_THINKING_LEVELS = {"off": "LOW", "minimal": "LOW", "low": "LOW", "medium": "MEDIUM", "high": "HIGH",
                          "xhigh": "MAX", "max": "MAX"}


class KinexAgent(BaseAgent):
    @staticmethod
    def configure_request_policy(options, policy):
        if policy != request_policy():
            raise ValueError("Unsupported benchmark request policy")
        return options

    def __init__(self, logs_dir, model_name=None, *, effort=None, reasoning_effort=None, models=None,
                 subscription=False, service_tier=None, max_steps=None, transport=None,
                 strict_usage=False, vertex=None, **kwargs):
        super().__init__(logs_dir=logs_dir, model_name=model_name, **kwargs)
        if not model_name:
            raise ValueError("Kinex requires an explicit model")
        self.identity = None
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
        if transport not in (None, "sse", "auto") or type(strict_usage) is not bool:
            raise ValueError("Invalid transport or strict_usage setting")
        if strict_usage and transport != "sse":
            raise ValueError("Strict usage requires SSE")
        self.transport, self.strict_usage = transport, strict_usage
        self._auth_cache = {}
        if subscription and not model_name.startswith("openai-codex/"):
            raise ValueError("Kinex Codex subscription requires an openai-codex model")
        if vertex is not None and not model_name.startswith(("anthropic/", "google-vertex/")):
            raise ValueError("Vertex AI requires an anthropic or google-vertex model")
        self.vertex = None if vertex is None else vertex_ai.validate(vertex)
        self.runtime = "/opt/kinex"

    @staticmethod
    def name():
        return "kinex"

    def version(self):
        return self.identity

    def _get_session_dir(self):
        return self.logs_dir

    def _convert_events_to_trajectory(self, session_dir):
        return trajectory(session_dir, self.model_name, self.identity)

    def populate_context_post_run(self, context):
        return populate_usage(self, context)

    async def setup(self, environment):
        result = await environment.exec(f"cat {self.runtime}/installation.json", timeout_sec=30)
        if result.return_code:
            raise RuntimeError("Kinex is not installed in the development image; rerun rlebench prepare")
        self.installation = json.loads(result.stdout)
        self.identity = self.installation["identity"]
        await self._setup_workspace(environment)

    async def _setup_workspace(self, environment):
        """Kinex-only hook: project the default workspace and instruction in place."""
        result = await environment.exec(
            "/opt/agent-python/bin/python -m rlebench2.agent_adapters.kinex.workspace",
            cwd="/workspace", timeout_sec=120,
        )
        if result.return_code:
            raise RuntimeError(result.stderr or result.stdout or "Kinex workspace setup failed")

    async def run(self, instruction, environment, context):
        from rlebench2.agent_adapters.instructions import agent_instruction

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
        await environment.upload_file(Path(__file__).with_name("run.mjs"), launcher)
        command = ["node", launcher, self.runtime, remote_config, remote]
        key = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY",
               "moonshotai": "MOONSHOT_API_KEY", "moonshotai-cn": "MOONSHOT_API_KEY"}.get(
                   self.model_name.split("/", 1)[0])
        credentials = {key: value} if key and (value := self._get_env(key)) else {}
        endpoint = {"openai": "OPENAI_BASE_URL", "anthropic": "ANTHROPIC_BASE_URL",
                    "moonshotai": "MOONSHOT_BASE_URL", "moonshotai-cn": "MOONSHOT_CN_BASE_URL"}.get(
                        self.model_name.split("/", 1)[0])
        if endpoint and (value := self._get_env(endpoint)):
            credentials[endpoint] = value
        variables = {**credentials, **self._extra_env,
                     "KINEX_CONFIG_DIR": f"/tmp/kinex-{run_id}/config",
                     "KINEX_DATA_DIR": f"/tmp/kinex-{run_id}/data",
                     "RLEBENCH_PROVIDER_AUDIT": f"/tmp/kinex-{run_id}/data/provider-requests.jsonl",
                     "PATH": "/opt/kinex/bin:/opt/agent-python/bin:/usr/local/bin:/usr/bin:/bin",
                     "UV_PYTHON_DOWNLOADS": "never",
                     "UV_PYTHON": "/opt/agent-python/bin/python",
                     "PYTHONPATH": "/opt/agent-python/lib/python3.12/site-packages",
                     **({"RLEBENCH_DEBUG_REQUESTS": f"{output}/debug-requests.jsonl"}
                        if self._get_env("RLEBENCH_DEBUG_REQUESTS") else {})}
        if self.subscription:
            for variable in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE"):
                variables[variable] = ""
            variables.pop("KINEX_AUTH_JSON_PATH", None)
        if self.vertex and self.model_name.startswith("google-vertex/"):
            # Pi's google-vertex provider authenticates with these Application Default Credentials itself.
            variables.update(GOOGLE_APPLICATION_CREDENTIALS=f"/tmp/kinex-{run_id}/vertex/credentials.json",
                             GOOGLE_CLOUD_PROJECT=self.vertex["project"],
                             GOOGLE_CLOUD_LOCATION=self.vertex["region"])
        elif self.vertex:
            # Pi's Anthropic client requires a key; run.mjs replaces it with a Vertex AI token.
            variables.update(ANTHROPIC_API_KEY="vertex-ai",
                             GOOGLE_APPLICATION_CREDENTIALS=f"/tmp/kinex-{run_id}/vertex/credentials.json")
        tier = "priority" if self.service_tier == "fast" else self.service_tier
        context.metadata = {"kinex_identity": self.identity, "fresh_session": True,
                            "usage_source": "Pi native session", "effort": self.effort,
                            "service_tier": tier, "max_steps": None,
                            "model_recording": False, "compaction": "native"}
        (self.logs_dir / "effective-model.json").write_text(json.dumps({
            "kinex_identity": self.identity, "kinex_version": self.installation.get("version"),
            "kinex_source": self.installation.get("source"),
            "model": self.model_name, "effort": self.effort, "service_tier": tier,
            "fresh_session": True, "max_steps": None,
            "model_recording": False, "compaction": "native",
            "transport": self.transport, "strict_usage": self.strict_usage,
            **({"vertex": self.vertex} if self.vertex else {}),
            **({"gemini_vertex_compat": {"thinking_level": GOOGLE_THINKING_LEVELS[self.effort or "high"],
                                         "auto_tool_mode": True}}
               if self.model_name.split("/", 1)[-1] in GEMINI_VERTEX_COMPAT_MODELS else {}),
            **request_policy(),
        }, indent=2))
        await environment.upload_file(self.logs_dir / "effective-model.json", remote_config)
        try:
            provider = self.model_name.split("/", 1)[0]
            models = copy.deepcopy(self.models or {"providers": {}})
            if endpoint and credentials.get(endpoint):
                models["providers"].setdefault(provider, {})["baseUrl"] = credentials[endpoint]
            if models["providers"]:
                directory = variables["KINEX_CONFIG_DIR"] + "/agent"
                result = await environment.exec(f"mkdir -p {directory}", timeout_sec=10)
                if result.return_code:
                    raise RuntimeError("Cannot create Kinex configuration directory")
                config = self.logs_dir / "models.json"
                config.write_text(json.dumps(models))
                await environment.upload_file(config, directory + "/models.json")
            if self.vertex:
                await vertex_ai.upload_credentials(environment, self._get_env,
                                                   variables["GOOGLE_APPLICATION_CREDENTIALS"])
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
                    owner = getattr(environment, "default_user", None)
                    protection = f"chmod 600 {remote_auth}"
                    if owner is not None:
                        protection = f"chown {shlex.quote(str(owner))} {remote_auth} && " + protection
                    result = await environment.exec(protection, user="root", timeout_sec=10)
                    if result.return_code:
                        raise RuntimeError("Cannot protect Kinex credentials file")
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
            if self.vertex:
                with contextlib.suppress(Exception):
                    await environment.exec(f"rm -rf /tmp/kinex-{run_id}/vertex", user="root", timeout_sec=10)
            # Harbor also collects the native log directory on cancellation.
            receipt = {"complete": False}
            with contextlib.suppress(Exception):
                exported = await environment.exec(
                    f"/opt/agent-python/bin/python -m rlebench2.agent_adapters.kinex.trace "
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
        if self.strict_usage:
            require_complete_usage(values)
