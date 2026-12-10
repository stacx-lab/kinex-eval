"""RoboCasa365 leaderboard scores of independent RoboCasa episodes: each split's mean task success over the 50 target
tasks, and their task-weighted overall (robocasa-benchmark/leaderboard scripts/weighted_overall.py)."""

import json
from collections import defaultdict

PROTOCOL = "independent-evaluation-v1"
# robocasa/utils/dataset_registry.py TARGET_TASKS by split, as kinex-sim task ids.
SPLITS = {
    "atomic_seen": (
        "close-blender-lid", "close-fridge", "close-toaster-oven-door", "coffee-setup-mug", "navigate-kitchen",
        "open-cabinet", "open-drawer", "open-stand-mixer-head", "pick-place-counter-to-cabinet",
        "pick-place-counter-to-stove", "pick-place-drawer-to-counter", "pick-place-sink-to-counter",
        "pick-place-toaster-to-counter", "slide-dishwasher-rack", "turn-off-stove", "turn-on-electric-kettle",
        "turn-on-microwave", "turn-on-sink-faucet"),
    "composite_seen": (
        "deliver-straw", "get-toasted-bread", "kettle-boiling", "load-dishwasher", "pack-identical-lunches",
        "pre-soak-pan", "prepare-coffee", "rinse-sink-basin", "scrub-cutting-board", "searing-meat",
        "set-up-cutting-station", "stack-bowls-cabinet", "steam-in-microwave", "stir-vegetables",
        "store-leftovers-in-bowl", "wash-lettuce"),
    "composite_unseen": (
        "arrange-bread-basket", "arrange-tea", "bread-selection", "categorize-condiments", "cutting-tool-selection",
        "garnish-pancake", "gather-tableware", "heat-kebab-sandwich", "make-ice-lemonade", "pan-transfer",
        "portion-hot-dogs", "recycle-bottles-by-type", "separate-freezer-rack", "waffle-reheat",
        "wash-fruit-colander", "weigh-ingredients"),
}
SPLIT_OF = {f"robocasa/{task}": split for split, tasks in SPLITS.items() for task in tasks}
# The leaderboard's evaluation kitchens: upstream's multi-task learning evaluation runs in the pretraining split.
SCENE = "pretrain"


def summarize_robocasa(trials):
    """One entry per agent, kinex-sim configuration and kitchen split whose independent episodes include target
    tasks. Rates cover valid episodes; leaderboard fields exist only for a complete cohort in the pretraining
    kitchens: every target task with the same number of episodes, all valid, no task/seed pair twice."""
    cohorts = defaultdict(list)
    for trial in trials:
        for row in trial["episodes"]:
            if row.get("protocol") == PROTOCOL and row.get("task_id") in SPLIT_OF:
                split = row.get("scene_split") or (row.get("scene") or {}).get("split")
                cohorts[(json.dumps(trial["agent"], sort_keys=True), row.get("sim_configuration"), split)].append(
                    row)
    reports = []
    for (agent, configuration, kitchens), rows in cohorts.items():
        pairs = [(row["task_id"], row["seed"]) for row in rows]
        duplicated = len(pairs) != len(set(pairs))
        tasks = defaultdict(list)
        for row in rows:
            tasks[row["task_id"]].append(row)
        rates = {}
        for task, episodes in tasks.items():
            valid = [row for row in episodes if row["valid"]]
            if valid:
                rates[task] = 100 * sum(bool(row["success"]) for row in valid) / len(valid)
        splits = {}
        for split, names in SPLITS.items():
            measured = [rates[f"robocasa/{task}"] for task in names if f"robocasa/{task}" in rates]
            splits[split] = {"tasks": len(measured), "expected_tasks": len(names),
                             "success": None if duplicated or not measured else sum(measured) / len(measured)}
        counts = sorted({len(episodes) for episodes in tasks.values()})
        complete = (not duplicated and set(tasks) == set(SPLIT_OF) and len(counts) == 1
                    and all(row["valid"] for row in rows))
        entry = {"agent": json.loads(agent), "sim_configuration": configuration, "kitchens": kitchens,
                 "observed": len(rows), "valid": sum(row["valid"] for row in rows),
                 "episodes_per_task": counts, "duplicate_task_seeds": duplicated,
                 "complete": complete, "splits": splits,
                 "overall": (None if any(s["success"] is None or s["tasks"] != s["expected_tasks"]
                                         for s in splits.values())
                             else round(sum(len(SPLITS[name]) * s["success"] for name, s in splits.items())
                                        / len(SPLIT_OF), 1)),
                 "denominator": "Valid episodes per task; splits average their tasks' rates."}
        if complete and kitchens == SCENE:
            entry["leaderboard"] = {f"{split}_success": round(splits[split]["success"], 2) for split in SPLITS}
        reports.append(entry)
    return reports
