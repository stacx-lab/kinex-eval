"""Resolve every benchmark goal against the public episode before an agent starts."""

import re
from string import Formatter

from rlebench2.agent_adapters.instructions import MARKER


def validate_instruction(value, *, resolved=False):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Task instruction must be nonempty text")
    if value.strip().startswith(("Complete the benchmark task", "Complete the episode's pickup instruction")):
        raise ValueError("Task instruction cannot be a task-name placeholder")
    if resolved and re.search(r"\{[^{}]+\}|<[A-Za-z_][\w -]*>", value):
        raise ValueError("Episode instruction contains unresolved scene fields")
    return value


def resolve_instruction(spec, description):
    template = spec["instruction_template"]
    policy = template["policy"]
    goal = validate_instruction(spec["task"]["instruction"])
    task = description["task"]
    if task["id"] != spec["task"]["id"]:
        raise ValueError("Public instruction belongs to a different task")
    # An empty native instruction is explicit (e.g. RoboTwin uses a catalog goal).
    # Never relabel RoboEnv's catalog fallback as a native episode instruction.
    native = task["native_instruction"]
    if not isinstance(native, str):
        raise ValueError("Native episode instruction must be text")
    if not native and task["id"].split("/", 1)[0] in {"robocasa", "libero", "robodojo", "behavior", "simple"}:
        raise ValueError("Missing native episode instruction; cannot supply sampled scene details")
    if native:
        validate_instruction(native, resolved=True)
    fields = set()
    if policy == "modified":
        for _, field, format_spec, conversion in Formatter().parse(goal):
            if field is not None:
                if not field.isidentifier() or format_spec or conversion:
                    raise ValueError("Instruction placeholders must be plain names")
                fields.add(field)
    elif policy != "original_native":
        raise ValueError("Unknown instruction policy")
    if fields != set(template["bindings"]):
        raise ValueError("Instruction placeholders and public bindings differ")
    values = {}
    for name, path in template["bindings"].items():
        value = task["context"]
        for key in path.split("."):
            value = value[key]
        if not isinstance(value, str) or not value.strip() or any(c in value for c in "{}\n\r"):
            raise ValueError(f"Invalid public instruction binding: {name}")
        values[name] = value
    effective = (native or goal) if policy == "original_native" else goal.format_map(values)
    validate_instruction(effective, resolved=True)
    prompt = template["prompt"]
    if not prompt.startswith(MARKER) or prompt.count(goal) != 1:
        raise ValueError("Invalid instruction prompt template")
    rendered_goal = effective
    if policy == "modified" and native and native != effective:
        rendered_goal += ("\n\n## Episode scene instruction\n\n" + native
                          + "\n\nUse this episode's objects and target assignments with the benchmark "
                          "goal above. The benchmark goal controls completion requirements.")
    return {"schema": "rlebench/episode-instruction/2", "task_id": spec["task"]["id"],
            "policy": policy, "native_instruction": native, "context": task["context"],
            "template": goal, "binding_paths": template["bindings"], "bindings": values,
            "instruction": effective, "prompt_template": prompt,
            "prompt": prompt.removeprefix(MARKER).replace(goal, rendered_goal, 1)}
