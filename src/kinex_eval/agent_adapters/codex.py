"""Stock Harbor Codex with owner-resolved task text before its model call."""

from harbor.agents.installed.codex import Codex

from kinex_eval.agent_adapters.instructions import agent_instruction
from kinex_eval.usage import populate_usage


class CodexAgent(Codex):
    async def run(self, instruction, environment, context):
        instruction = await agent_instruction(instruction, environment)
        await super().run(instruction, environment, context)

    def populate_context_post_run(self, context):
        populate_usage(self, context)
