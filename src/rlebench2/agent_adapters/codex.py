"""Stock Harbor Codex with owner-resolved task text before its model call."""

from harbor.agents.installed.codex import Codex

from rlebench2.agent_adapters.instructions import agent_instruction


class CodexAgent(Codex):
    async def run(self, instruction, environment, context):
        instruction = await agent_instruction(instruction, environment)
        await super().run(instruction, environment, context)
