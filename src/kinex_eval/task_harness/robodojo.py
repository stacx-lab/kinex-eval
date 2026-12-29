"""The RoboDojo protocol: upstream's evaluation set as independent episodes, scored per dimension."""

import hashlib
import json
import random
from collections import Counter

PROTOCOL = "robodojo-v1"
DIMENSIONS = {"generalization": 12, "precision": 8, "long_horizon": 8, "memory": 6, "open": 8}
# RoboDojo's Agent Track averages these dimensions; Open is not included.
AGENT_TRACK = ("generalization", "precision", "long_horizon", "memory")
# Upstream's evaluation set (scripts/internal/summarize_result.py): at evaluation seed 0, a task's first 50 saved
# layouts in native order; a Generalization task's first 25 standard and first 25 _random ones.
NATIVE_ORDER = "native-layout-order-v1"
NATIVE_EPISODES = 50
SEEDED_PAIR = "seeded-native-layouts-v1"


def validate_protocol(protocol):
    settings = protocol.evaluation
    tasks = settings.get("tasks", {})
    sampling = settings.get("layout_sampling", NATIVE_ORDER)
    expected = {NATIVE_ORDER: NATIVE_EPISODES, SEEDED_PAIR: 2}.get(sampling)
    if (tuple(protocol.seeds) != (0,) or protocol.episodes != expected or protocol.memory_retention != "reset"
            or protocol.previous_episode_feedback or protocol.task_seeds or protocol.instruction_overrides
            or protocol.instruction_bindings or protocol.instruction_source != "native_detailed"
            or Counter(t.get("dimension") for t in tasks.values()) != DIMENSIONS):
        raise ValueError("RoboDojo requires its 42 tasks in five dimensions, upstream's 50 layouts at seed 0 or the explicit seeded pair, "
                         "native detailed instructions and independent episodes")


def saved_layouts(natives, launch_task, native, count):
    """A variant's first count saved layouts in native numeric order, as the prepared inventory lists them."""
    if launch_task not in natives or natives[launch_task]["native_task"] != native:
        raise ValueError(f"Prepared kinex-sim inventory lacks RoboDojo task: {launch_task}")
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
    sampling = benchmark.protocol.evaluation.get("layout_sampling", NATIVE_ORDER)
    per = (2 if sampling == SEEDED_PAIR else NATIVE_EPISODES) // len(variants)
    plan = []
    for variant in variants:
        launch_task, native = ((task_id + "-random", metadata["native_task"] + "_random") if variant == "random"
                               else (task_id, metadata["native_task"]))
        layouts = saved_layouts(natives, launch_task, native, per)
        sampling_info = {}
        if sampling == SEEDED_PAIR:
            # Protocol 0.14 draws without replacement from the entire saved inventory, per variant.
            key = json.dumps([SEEDED_PAIR, task_id, variant, 0], separators=(",", ":"))
            generator = random.Random(int(hashlib.sha256(key.encode()).hexdigest(), 16))
            pool = list(natives[launch_task]["saved_layouts"])
            layouts = [pool.pop(generator.randrange(len(pool))) for _ in range(per)]
            sampling_info = {"trial_seed": 0, "sampling_seed": 0, "sampling_seeds": [0]}
        for selected in layouts:
            plan.append({"seed": selected["layout_id"], "launch_task": launch_task, "native_task": native,
                         "evaluation": {"protocol": PROTOCOL, "task_id": task_id, "dimension": metadata["dimension"],
                                        "layout_sampling": sampling, "native_eval_seed": 0, **sampling_info,
                                        "layout_slot": len(plan), "variant": variant, **selected}})
    return plan
