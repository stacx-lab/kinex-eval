"""Stock Claude Code with native request recovery and explicit model identity."""

from pathlib import PurePosixPath

from harbor.agents.installed.claude_code import ClaudeCode
from packaging.version import Version

from rlebench2.agent_adapters.instructions import agent_instruction
from rlebench2.io import write_json
from rlebench2.usage import populate_usage

from . import vertex as vertex_ai


class ClaudeCodeAgent(ClaudeCode):
    @staticmethod
    def configure_request_policy(options, policy):
        options.setdefault("version", "2.1.296")
        if Version(options["version"]) < Version("2.1.295"):
            raise ValueError("Claude Code >=2.1.295 is required for bounded capacity retries")
        wait = options.pop("capacity_retry_wait_ms", 28_800_000)
        if type(wait) is not int or wait <= 0:
            raise ValueError("capacity_retry_wait_ms must be a positive integer")
        options["extra_env"] = {**options.get("extra_env", {}),
            "CLAUDE_CODE_MAX_RETRIES": str(policy["max_request_retries"]),
            "CLAUDE_CODE_RETRY_WATCHDOG": "1",
            "CLAUDE_CODE_RETRY_WATCHDOG_MAX_WAIT_MS": str(wait)}
        return options

    def _native_auth_env(self):
        return super()._resolve_auth_env()

    def _resolve_auth_env(self):
        env = self._native_auth_env()
        model = self._resolved_model_name()
        env.update({f"ANTHROPIC_DEFAULT_{tier}_MODEL": model
                    for tier in ("OPUS", "SONNET", "HAIKU", "FABLE")})
        env.update(CLAUDE_CODE_SUBAGENT_MODEL=model, CLAUDE_CODE_SUBAGENT_MODEL_FORCE="1",
                   CLAUDE_CODE_WORKFLOW_SUBAGENT_MODEL=model,
                   CLAUDE_CODE_NO_MODEL_FALLBACK="1",
                   CLAUDE_CODE_DISABLE_OFFICIAL_MARKETPLACE_AUTOINSTALL="1",
                   DISABLE_AUTOUPDATER="1")
        effort = self._resolved_flags.get("reasoning_effort")
        if effort:
            env["CLAUDE_CODE_EFFORT_LEVEL"] = effort
        return env

    def build_cli_flags(self):
        if self._resolved_flags.get("fallback_model"):
            raise ValueError("Benchmark Claude Code does not allow model fallback")
        return (super().build_cli_flags()
                + " --setting-sources '' --strict-mcp-config --mcp-config '{\"mcpServers\":{}}'")

    async def run(self, instruction, environment, context):
        instruction = await agent_instruction(instruction, environment)
        write_json(self.logs_dir / "effective-model.json", {
            "harness": "claude-code", "model": self._resolved_model_name(),
            "reasoning_effort": self._resolved_flags.get("reasoning_effort"),
            "version": self._version, "subagent_model_forced": True,
            "model_fallback": False, "request_policy": {
                "max_request_retries": self._get_env("CLAUDE_CODE_MAX_RETRIES"),
                "capacity_retry_wait_ms": self._get_env("CLAUDE_CODE_RETRY_WATCHDOG_MAX_WAIT_MS"),
                "capacity_retries": "native watchdog, bounded by wait time and task timeout",
                "usage_accounting": "reported-responses"}})
        await super().run(instruction, environment, context)

    def populate_context_post_run(self, context):
        populate_usage(self, context)


class VertexClaudeCodeAgent(ClaudeCodeAgent):
    """Claude Code against Claude on Vertex AI with the host's Application Default Credentials."""

    _REMOTE_CREDENTIALS = PurePosixPath("/tmp/claude-code-vertex/credentials.json")

    def __init__(self, *args, vertex=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.vertex = vertex_ai.validate(vertex)

    def _native_auth_env(self):
        return {"CLAUDE_CODE_USE_VERTEX": "1",
                "ANTHROPIC_VERTEX_PROJECT_ID": self.vertex["project"],
                "CLOUD_ML_REGION": self.vertex["region"],
                "GOOGLE_APPLICATION_CREDENTIALS": self._REMOTE_CREDENTIALS.as_posix()}

    async def run(self, instruction, environment, context):
        await vertex_ai.upload_credentials(environment, self._get_env,
                                           self._REMOTE_CREDENTIALS.as_posix())
        await super().run(instruction, environment, context)
