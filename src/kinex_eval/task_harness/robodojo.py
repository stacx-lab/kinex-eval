"""The RoboDojo protocol: upstream's evaluation set as independent episodes, scored per dimension."""

import re
from collections import Counter

PROTOCOL = "robodojo-v1"
DIMENSIONS = {"generalization": 12, "precision": 8, "long_horizon": 8, "memory": 6, "open": 8}
# RoboDojo's Agent Track averages these dimensions; Open is not included.
AGENT_TRACK = ("generalization", "precision", "long_horizon", "memory")
# Upstream's evaluation set (scripts/internal/summarize_result.py): at evaluation seed 0, a task's first 50 saved
# layouts in native order; a Generalization task's first 25 standard and first 25 _random ones.
NATIVE_ORDER = "native-layout-order-v1"
NATIVE_EPISODES = 50


def validate_protocol(protocol):
    settings = protocol.evaluation
    tasks = settings.get("tasks", {})
    if (tuple(protocol.seeds) != (0,) or protocol.episodes != NATIVE_EPISODES or protocol.memory_retention != "reset"
            or protocol.previous_episode_feedback or protocol.task_seeds or protocol.instruction_overrides
            or protocol.instruction_bindings or protocol.instruction_source != "native_detailed"
            or Counter(t.get("dimension") for t in tasks.values()) != DIMENSIONS):
        raise ValueError("RoboDojo requires its 42 tasks in five dimensions, upstream's 50 layouts at seed 0, "
                         "native detailed instructions and independent episodes")
    revision = settings.get("source", {}).get("native_revision")
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("RoboDojo requires a pinned native_revision")


def saved_layouts(natives, task, launch_task, native, count):
    """A variant's first count saved layouts in native numeric order, as the prepared inventory lists them."""
    if launch_task not in natives or natives[launch_task]["native_task"] != native:
        raise ValueError(f"Prepared kinex-sim inventory lacks RoboDojo task: {launch_task}")
    if natives[launch_task]["robot"] != task["robot"]:
        raise ValueError(f"RoboDojo robot mismatch: {launch_task}")
    layouts = natives[launch_task].get("saved_layouts", [])
    if (len(layouts) < count
            or [entry.get("layout_id") for entry in layouts] != list(range(len(layouts)))
            or any(not entry.get("layout_sha256") or not entry.get("layout_file") for entry in layouts)):
        raise ValueError(f"Missing or invalid saved-layout inventory for {launch_task}; rerun prepare-sim")
    return layouts[:count]


def episode_plan(benchmark, task, natives):
    """Freeze each episode's saved layout: upstream's evaluation set, in its order."""
    task_id = task["id"]
    if benchmark.protocol.version != PROTOCOL:
        return [{"seed": seed, "launch_task": task_id, "native_task": natives[task_id]["native_task"]}
                for seed in benchmark.seeds(task_id)]
    metadata = benchmark.protocol.evaluation["tasks"][task_id]
    # Generalization tasks run standard and native _random layouts, the others standard ones.
    variants = ("standard", "random") if metadata["dimension"] == "generalization" else ("standard",)
    per = NATIVE_EPISODES // len(variants)
    plan = []
    for variant in variants:
        launch_task, native = ((task_id + "-random", metadata["native_task"] + "_random") if variant == "random"
                               else (task_id, metadata["native_task"]))
        for selected in saved_layouts(natives, task, launch_task, native, per):
            plan.append({"seed": selected["layout_id"], "launch_task": launch_task, "native_task": native,
                         "evaluation": {"protocol": PROTOCOL, "task_id": task_id, "dimension": metadata["dimension"],
                                        "layout_sampling": NATIVE_ORDER, "native_eval_seed": 0,
                                        "layout_slot": len(plan), "variant": variant, **selected}})
    return plan
