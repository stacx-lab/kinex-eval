"""Kinex prompt projection without importing the host-side Harbor adapter."""

from ..instructions import DEVICE_ACCESS, SAVED_RESOURCES

WORKSPACE_GUIDANCE = """Work in `/workspace`. Use the registered devices in `.kinex/devices/`
and the robot specification in `.kinex/workspace.yaml`.
The Kinex adapter installs and refreshes these resources
for the current episode. Use Kinex's device tools and profiles for action schemas,
units, frames, and feedback. Device `stop` follows its declared affected-device
scope; `roboenv stop --endpoint "$ROBOENV_ENDPOINT"` finalizes the assigned simulation
and returns its final judgment.
Improve existing tools, skills, and memos in place.
"""

KINEX_SAVED_RESOURCES = SAVED_RESOURCES.replace("`tools/`", "`.kinex/tools/`").replace(
    "`skills/`", "`.kinex/skills/`"
).replace("`memos/`", "`.kinex/memos/`")


def adapt_instruction(instruction):
    """Project the common task onto Kinex's native workspace paths."""
    instruction = instruction.replace(SAVED_RESOURCES, KINEX_SAVED_RESOURCES)
    if "from robobridge import" in instruction or "running rosbridge environment" in instruction:
        return instruction
    if DEVICE_ACCESS in instruction:
        return instruction.replace(DEVICE_ACCESS, WORKSPACE_GUIDANCE)
    if WORKSPACE_GUIDANCE not in instruction:
        instruction += "\n\n" + WORKSPACE_GUIDANCE
    return instruction
