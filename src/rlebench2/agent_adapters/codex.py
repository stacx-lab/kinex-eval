"""Stock Harbor Codex with owner-resolved task text before its model call."""

from harbor.agents.installed.codex import Codex

from rlebench2.agent_adapters.instructions import agent_instruction
from rlebench2.io import write_json
from rlebench2.usage import load_usage


class CodexAgent(Codex):
    async def run(self, instruction, environment, context):
        instruction = await agent_instruction(instruction, environment)
        await super().run(instruction, environment, context)

    def populate_context_post_run(self, context):
        super().populate_context_post_run(context)
        values = load_usage(self.logs_dir)
        if values is not None:
            context.metadata = dict(context.metadata or {})
            context.metadata["token_usage"] = values
            context.n_input_tokens = values["input_tokens"]
            context.n_cache_tokens = values["cached_input_tokens"]
            context.n_output_tokens = values["output_tokens"]
            context.cost_usd = None
            write_json(self.logs_dir / "usage-audit.json", values)
