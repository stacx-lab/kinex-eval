"""The RoboDojo protocol: independent episodes on saved layouts sampled per seed, scored per dimension."""

import hashlib
import json
import random
import re
from collections import Counter

PROTOCOL = "robodojo-v1"
DIMENSIONS = {"generalization": 12, "precision": 8, "long_horizon": 8, "memory": 6, "open": 8}
LAYOUT_SAMPLING = "seeded-native-layouts-v1"
LAYOUT_SLOTS = 2


def validate_protocol(protocol):
    settings = protocol.evaluation
    tasks = settings.get("tasks", {})
    if (protocol.episodes != LAYOUT_SLOTS * len(protocol.seeds) or protocol.memory_retention != "reset"
            or protocol.previous_episode_feedback or protocol.task_seeds or protocol.instruction_overrides
            or protocol.instruction_bindings or protocol.instruction_source != "native_detailed"
            or Counter(t.get("dimension") for t in tasks.values()) != DIMENSIONS):
        raise ValueError("RoboDojo requires its 42 tasks in five dimensions, two layouts per seed, native "
                         "detailed instructions and independent episodes")
    revision = settings.get("source", {}).get("native_revision")
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("RoboDojo requires a pinned native_revision")


def episode_plan(benchmark, task, natives):
    """Freeze seed-controlled sampling without replacement from native layouts."""
    task_id = task["id"]
    if benchmark.protocol.version != PROTOCOL:
        return [{"seed": seed, "launch_task": task_id, "native_task": natives[task_id]["native_task"]}
                for seed in benchmark.seeds(task_id)]
    metadata = benchmark.protocol.evaluation["tasks"][task_id]
    generalization = metadata["dimension"] == "generalization"
    seeds = list(benchmark.protocol.seeds)
    plan = []
    pools = {}
    for seed in seeds:
        generators = {}
        for slot in range(LAYOUT_SLOTS):
            randomized = generalization and slot == 1
            launch_task = task_id + ("-random" if randomized else "")
            native = metadata["native_task"] + ("_random" if randomized else "")
            if launch_task not in natives or natives[launch_task]["native_task"] != native:
                raise ValueError(f"Prepared kinex-sim inventory lacks RoboDojo task: {launch_task}")
            if natives[launch_task]["robot"] != task["robot"]:
                raise ValueError(f"RoboDojo robot mismatch: {launch_task}")
            variant = "random" if randomized else "standard"
            if variant not in pools:
                layouts = natives[launch_task].get("saved_layouts", [])
                # Generalization draws one standard and one _random layout per seed, other tasks two standard ones.
                required = len(seeds) * (1 if generalization else LAYOUT_SLOTS)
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
                         "evaluation": {"protocol": PROTOCOL, "task_id": task_id,
                                        "dimension": metadata["dimension"], "trial_seed": seed,
                                        "sampling_seed": seed, "sampling_seeds": seeds,
                                        "layout_sampling": LAYOUT_SAMPLING,
                                        "native_eval_seed": 0, "layout_slot": slot, "variant": variant,
                                        **selected}})
    return plan
