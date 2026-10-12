"""Bind catalog goals to public episode facts before an agent starts."""

import re
from string import Formatter

from rlebench2.agent_adapters.instructions import MARKER


def validate_instruction(value, *, resolved=False):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Task instruction must be nonempty text")
    if value.strip().startswith(("Complete the benchmark task", "Complete the episode's pickup instruction")):
        raise ValueError("Task instruction cannot be a task-name placeholder")
    if resolved and re.search(r"[{}]|<[A-Za-z_][\w -]*>", value):
        raise ValueError("Episode instruction contains unresolved scene fields")
    return value


def validate_bindings(goal, bindings):
    """Every catalog field must have one explicit public-context binding."""
    validate_instruction(goal)
    fields = set()
    for _, field, format_spec, conversion in Formatter().parse(goal):
        if field is not None:
            if not field.isidentifier() or format_spec or conversion:
                raise ValueError("Instruction placeholders must be plain names")
            fields.add(field)
    if fields != set(bindings):
        raise ValueError("Instruction placeholders and public bindings differ")
    # Also reject legacy angle placeholders and malformed literal braces at build time.
    validate_instruction(goal.format_map(dict.fromkeys(fields, "scene value")), resolved=True)


def resolve_instruction(spec, description):
    template = spec["instruction_template"]
    goal = validate_instruction(spec["task"]["instruction"])
    validate_bindings(goal, template["bindings"])
    task = description["task"]
    if task["id"] != spec["task"]["id"]:
        raise ValueError("Public instruction belongs to a different task")
    values = {}
    for name, path in template["bindings"].items():
        value = task["context"]
        for key in path.split("."):
            if not isinstance(value, dict) or key not in value:
                raise ValueError(f"Missing public instruction binding: {name} ({path})")
            value = value[key]
        if not isinstance(value, str) or not value.strip() or any(c in value for c in "{}\n\r"):
            raise ValueError(f"Invalid public instruction binding: {name}")
        values[name] = value
    effective = goal.format_map(values) if values else goal
    validate_instruction(effective, resolved=True)
    prompt = template["prompt"]
    if not prompt.startswith(MARKER) or prompt.count(goal) != 1:
        raise ValueError("Invalid instruction prompt template")
    # Policy records authorship provenance; neither it nor native wording selects the goal.
    return {"schema": "rlebench/episode-instruction/3", "task_id": spec["task"]["id"],
            "source": "catalog", "policy": template["policy"],
            "native_instruction": task.get("native_instruction", ""), "context": task["context"],
            "template": goal, "binding_paths": template["bindings"], "bindings": values,
            "instruction": effective, "prompt_template": prompt,
            "prompt": prompt.removeprefix(MARKER).replace(goal, effective, 1)}
