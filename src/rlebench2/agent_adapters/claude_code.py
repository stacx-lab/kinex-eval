"""Stock Claude Code with native request recovery and explicit model identity."""

from harbor.agents.installed.claude_code import ClaudeCode
from packaging.version import Version

from rlebench2.agent_adapters.instructions import agent_instruction
from rlebench2.io import write_json
from rlebench2.usage import load_usage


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

    def _resolve_auth_env(self):
        env = super()._resolve_auth_env()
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
        super().populate_context_post_run(context)
        usage = load_usage(self.logs_dir)
        if usage is not None:
            context.n_input_tokens = usage["input_tokens"]
            context.n_output_tokens = usage["output_tokens"]
            context.n_cache_tokens = usage["cached_input_tokens"]
            # Native list-price cost is not the subscription's actual charge.
            context.cost_usd = None
            context.metadata = {**(context.metadata or {}), "token_usage": usage}
            write_json(self.logs_dir / "usage-audit.json", usage)
