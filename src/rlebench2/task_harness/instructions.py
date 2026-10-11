"""Resolve explicitly configured goal templates from public episode context."""

from string import Formatter

from rlebench2.agent_adapters.instructions import MARKER


def resolve_instruction(spec, description):
    template = spec["instruction_template"]
    goal = spec["task"]["instruction"]
    fields = set()
    for _, field, format_spec, conversion in Formatter().parse(goal):
        if field is not None:
            if not field.isidentifier() or format_spec or conversion:
                raise ValueError("Instruction placeholders must be plain names")
            fields.add(field)
    if fields != set(template["bindings"]):
        raise ValueError("Instruction placeholders and public bindings differ")
    values = {}
    for name, path in template["bindings"].items():
        value = description["task"]["context"]
        for key in path.split("."):
            value = value[key]
        if not isinstance(value, str) or not value.strip() or any(c in value for c in "{}\n\r"):
            raise ValueError(f"Invalid public instruction binding: {name}")
        values[name] = value
    effective = goal.format_map(values)
    prompt = template["prompt"]
    if not prompt.startswith(MARKER) or prompt.count(goal) != 1:
        raise ValueError("Invalid instruction prompt template")
    return {"schema": "rlebench/episode-instruction/1", "task_id": spec["task"]["id"],
            "template": goal, "binding_paths": template["bindings"], "bindings": values,
            "instruction": effective, "prompt_template": prompt,
            "prompt": prompt.removeprefix(MARKER).replace(goal, effective, 1)}
