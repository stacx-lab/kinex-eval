"""Kinex prompt projection without importing the host-side Harbor adapter."""

from ..instructions import SAVED_RESOURCES

KINEX_SAVED_RESOURCES = SAVED_RESOURCES.replace("`tools/`", "`.kinex/tools/`").replace(
    "`skills/`", "`.kinex/skills/`"
).replace("`memos/`", "`.kinex/memos/`")


def adapt_instruction(instruction):
    """Project the common task onto Kinex's native workspace paths."""
    return instruction.replace(SAVED_RESOURCES, KINEX_SAVED_RESOURCES)
