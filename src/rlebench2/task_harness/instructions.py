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


def context_values(context, bindings):
    values = {}
    for name, path in bindings.items():
        value = context
        for key in path.split("."):
            if not isinstance(value, dict) or key not in value:
                raise ValueError(f"Missing public instruction binding: {name} ({path})")
            value = value[key]
        values[name] = value
    return values


def bound_values(goal, instruction, bindings):
    """Recover values from a provider that binds placeholders by name, privately."""
    if any(path != name for name, path in bindings.items()):
        raise ValueError("Provider-bound placeholders must bind to the same name")
    pattern, seen = "", set()
    for literal, field, _, _ in Formatter().parse(goal):
        pattern += re.escape(literal)
        if field is not None:
            pattern += f"(?P={field})" if field in seen else f"(?P<{field}>.+?)"
            seen.add(field)
    match = re.fullmatch(pattern, instruction or "", flags=re.DOTALL)
    if match is None:
        raise ValueError("Provider instruction does not match the catalog goal")
    return {name: match.group(name) for name in bindings}


def resolve_instruction(spec, description):
    template = spec["instruction_template"]
    goal = validate_instruction(spec["task"]["instruction"])
    validate_bindings(goal, template["bindings"])
    task = description["task"]
    if task["id"] != spec["task"]["id"]:
        raise ValueError("Public instruction belongs to a different task")
    if template["policy"] == "native":
        native = validate_instruction(task.get("native_instruction"), resolved=True)
        prompt = template["prompt"]
        if not prompt.startswith(MARKER) or prompt.count(goal) != 1:
            raise ValueError("Invalid native instruction template")
        return {"schema": "rlebench/episode-instruction/3", "task_id": spec["task"]["id"],
                "source": "native", "policy": "native", "native_instruction": native,
                "instruction": native, "prompt_template": prompt,
                "prompt": prompt.removeprefix(MARKER).replace(goal, native, 1)}
    if template["policy"] == "native_with_openrua_supplements":
        native = validate_instruction(task.get("native_instruction"), resolved=True)
        reference = template.get("reference_instruction")
        effective = (validate_instruction(reference, resolved=True) if reference else native)
        effective += "\n\n" + template["supplement"] if template["supplement"] else ""
        prompt = template["prompt"]
        if not prompt.startswith(MARKER) or prompt.count(goal) != 1:
            raise ValueError("Invalid native instruction template")
        return {"schema": "rlebench/episode-instruction/3", "task_id": spec["task"]["id"],
                "source": "openrua_native_reference" if reference else "native",
                "policy": template["policy"], "native_instruction": native,
                "reference_instruction": reference,
                "supplement": template["supplement"], "instruction": effective,
                "prompt_template": prompt, "prompt": prompt.removeprefix(MARKER).replace(goal, effective, 1)}
    values = (context_values(task["context"], template["bindings"]) if "context" in task
              else bound_values(goal, task["instruction"], template["bindings"]))
    for name, value in values.items():
        if not isinstance(value, str) or not value.strip() or any(c in value for c in "{}\n\r"):
            raise ValueError(f"Invalid public instruction binding: {name}")
    effective = goal.format_map(values) if values else goal
    validate_instruction(effective, resolved=True)
    prompt = template["prompt"]
    if not prompt.startswith(MARKER) or prompt.count(goal) != 1:
        raise ValueError("Invalid instruction prompt template")
    # Policy records authorship provenance; neither it nor native wording selects the goal.
    return {"schema": "rlebench/episode-instruction/3", "task_id": spec["task"]["id"],
            "source": "catalog", "policy": template["policy"],
            "native_instruction": task.get("native_instruction", ""), "context": task.get("context", {}),
            "template": goal, "binding_paths": template["bindings"], "bindings": values,
            "instruction": effective, "prompt_template": prompt,
            "prompt": prompt.removeprefix(MARKER).replace(goal, effective, 1)}
