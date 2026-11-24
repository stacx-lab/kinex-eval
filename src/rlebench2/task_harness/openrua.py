"""OpenRUA's published RoboDojo evaluation settings on the shared ROS harness."""

import hashlib
import json
import random
import re
from collections import Counter

DIMENSIONS = {"generalization": 12, "precision": 8, "long_horizon": 8, "memory": 6, "open": 8}
LAYOUT_SAMPLING = "seeded-native-layouts-v1"


def validate_protocol(protocol):
    settings = protocol.evaluation
    tasks = settings.get("tasks", {})
    if (protocol.episodes != 6 or protocol.seeds != (0, 1, 2) or protocol.safety_timeout_sec != 10800
            or protocol.memory_retention != "reset" or protocol.previous_episode_feedback
            or protocol.task_seeds or protocol.instruction_overrides or protocol.instruction_bindings
            or Counter(t.get("dimension") for t in tasks.values()) != DIMENSIONS
            or set(tasks) != set(protocol.task_step_limits)):
        raise ValueError("OpenRUA requires 42 tasks, 3 seeds x 2 layouts, 3h, native budgets and independent episodes")
    if protocol.instruction_source == "native_detailed":
        revision = settings.get("source", {}).get("native_instruction_commit")
        if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise ValueError("Native detailed instructions require a pinned native_instruction_commit")
        if "supplements" in settings or any("reference_instruction" in t for t in tasks.values()):
            raise ValueError("The native instruction pair cannot use additional task wording")
        return
    supplements = settings.get("supplements", {}).get("tasks", {})
    for task_id, task in tasks.items():
        native = task["native_task"]
        if native not in supplements or not isinstance(supplements[native], list):
            raise ValueError(f"Missing OpenRUA supplements: {native}")
        if task["dimension"] == "generalization" and native + "_random" not in supplements:
            raise ValueError(f"Missing OpenRUA random variant: {task_id}")


def episode_plan(benchmark, task, natives):
    """Freeze seed-controlled sampling without replacement from native layouts."""
    task_id = task["id"]
    if benchmark.protocol.version != "openrua-v1":
        return [{"seed": seed, "launch_task": task_id, "native_task": natives[task_id]["native_task"]}
                for seed in benchmark.seeds(task_id)]
    metadata = benchmark.protocol.evaluation["tasks"][task_id]
    generalization = metadata["dimension"] == "generalization"
    plan = []
    pools = {}
    for seed in benchmark.protocol.seeds:
        generators = {}
        for slot in range(2):
            randomized = generalization and slot == 1
            launch_task = task_id + ("-random" if randomized else "")
            native = metadata["native_task"] + ("_random" if randomized else "")
            if launch_task not in natives or natives[launch_task]["native_task"] != native:
                raise ValueError(f"Prepared rosbridge inventory lacks OpenRUA task: {launch_task}")
            if natives[launch_task]["robot"] != task["robot"]:
                raise ValueError(f"OpenRUA robot mismatch: {launch_task}")
            variant = "random" if randomized else "standard"
            if variant not in pools:
                layouts = natives[launch_task].get("saved_layouts", [])
                required = 3 if generalization else 6
                if (len(layouts) < required
                        or [entry.get("layout_id") for entry in layouts] != list(range(len(layouts)))
                        or any(not entry.get("layout_sha256") or not entry.get("layout_file") for entry in layouts)):
                    raise ValueError(f"Missing or invalid saved-layout inventory for {launch_task}; rerun prepare-sim")
                pools[variant] = list(layouts)
            if variant not in generators:
                key = json.dumps([LAYOUT_SAMPLING, task_id, variant, seed], separators=(",", ":"))
                generators[variant] = random.Random(int(hashlib.sha256(key.encode()).hexdigest(), 16))
            pool = pools[variant]
            selected = pool.pop(generators[variant].randrange(len(pool)))
            plan.append({"seed": selected["layout_id"],
                         "launch_task": launch_task, "native_task": native,
                         "evaluation": {"protocol": "openrua-v1", "task_id": task_id,
                                        "dimension": metadata["dimension"], "trial_seed": seed,
                                        "sampling_seed": seed, "layout_sampling": LAYOUT_SAMPLING,
                                        "native_eval_seed": 0, "layout_slot": slot, "variant": variant,
                                        **selected}})
    return plan


def supplement(settings, native):
    rules = settings["supplements"]["tasks"][native]
    if not rules:
        return ""
    return (f"## Additional task requirements: {native}\n\n"
            "These clarify the task instruction, including the required sequence.\n\n"
            + "\n".join(f"- {rule}" for rule in rules))
