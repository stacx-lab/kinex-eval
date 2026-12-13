"""Shared episode instruction guidance; robot facts and contracts belong to kinex-sim."""

import hashlib
import json

MARKER = "<!-- kinex-eval:resolved-episode-instruction -->\n"


def template_digest(template):
    """The public export names its template by digest: the template holds the catalog goal, which the agent must not read."""
    return hashlib.sha256(template.encode()).hexdigest()


async def agent_instruction(instruction, environment):
    """Read the public owner export before a model call; plain goals need no I/O."""
    if not instruction.startswith(MARKER):
        return instruction
    result = await environment.exec(
        "/opt/agent-python/bin/python -m kinex_eval.workspace --instruction",
        timeout_sec=30,
    )
    if result.return_code:
        raise RuntimeError(result.stderr or result.stdout or "Cannot read owner-resolved episode instruction")
    record = json.loads(result.stdout)
    if record["prompt_template_sha256"] != template_digest(instruction):
        raise ValueError("Resolved instruction belongs to a different task or episode")
    return record["prompt"]


SAVED_RESOURCES = """Maintain reusable code in `tools/`, skills in `skills/`, and concise working notes
in `memos/`. Improve existing files in place as you learn, replacing outdated
content. Create a new file only when no existing resource fits; do not create
per-attempt reflections or numbered copies. These files persist across fresh
conversations. Update them before finishing your response."""

