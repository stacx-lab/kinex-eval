"""RoboDojo means and complete usage from independent, normally completed sessions."""

import json
from collections import Counter, defaultdict
from statistics import mean

from .io import read_json
from .task_harness.robodojo import AGENT_TRACK, DIMENSIONS, NATIVE_EPISODES, PROTOCOL, SEEDED_PAIR
from .usage import load_usage, require_complete_usage

USAGE_FIELDS = ("n_input_tokens", "n_output_tokens", "n_fresh_input_tokens",
                "n_cache_read_tokens", "n_cache_write_tokens", "n_reasoning_tokens",
                "n_total_tokens", "cost_usd")


def complete_accounting(usage):
    try:
        require_complete_usage(usage)
    except RuntimeError:
        return False
    return (usage.get("accounting") == "successful-responses"
            and usage.get("session_complete") is True
            and (usage.get("cost") or {}).get("complete") is True
            and usage.get("cost_usd") is not None)


def accepted_trial(path):
    """Read sealed receipts only; report rendering and trajectory analysis are offline."""
    try:
        result = read_json(path)
        steps = result.get("step_results") or []
        if result.get("exception_info") or len(steps) != 1:
            return None
        step = steps[0]
        if step.get("exception_info") or not (step.get("agent_execution") or {}).get("finished_at"):
            return None
        directory = path.parent / "steps" / step["step_name"]
        evidence = read_json(directory / "verifier/episode.json")
        if (evidence.get("valid") is True and evidence.get("transition_valid", True)
                and complete_accounting(load_usage(directory / "agent"))):
            return result["task_name"].rsplit("/", 1)[-1]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return None


def accepted_episode(row):
    """Task failure is valid; a broken session or incomplete accounting is not."""
    usage = row.get("usage_details") or {}
    return (row.get("evidence_valid") is True and row.get("transition_valid", True)
            and row.get("execution", {}).get("status") == "finished"
            and not row.get("trial_exception")
            and complete_accounting(usage)
            and all(row.get("usage", {}).get(field) is not None for field in USAGE_FIELDS))


def resources(rows):
    result = {field: {"total": sum(r["usage"][field] for r in rows),
                      "mean": mean(r["usage"][field] for r in rows)} for field in USAGE_FIELDS}
    for field in ("wall_time_sec", "steps", "simulation_time_s"):
        values = [r.get(field) for r in rows]
        complete = all(value is not None for value in values)
        result[field] = {"total": sum(values) if complete else None,
                         "mean": mean(values) if complete else None}
    result["episodes"] = len(rows)
    result["cost_kind"] = "api_equivalent_estimate"
    return result


def native_layout(row):
    """Read the simulator's actual layout. Older evidence called this effective_layout."""
    init = row.get("initialization") or {}
    return row.get("native_task"), init.get("layout_id", init.get("effective_layout"))


def summarize_robodojo(trials):
    groups = defaultdict(list)
    for trial in trials:
        for row in trial["episodes"]:
            if row.get("evaluation", {}).get("protocol") == PROTOCOL:
                groups[json.dumps({"agent": trial["agent"], "configuration": row.get("evaluation_config"),
                                   "sim_configuration": row.get("sim_configuration"),
                                   "layout_sampling": row["evaluation"].get("layout_sampling")},
                                  sort_keys=True)].append({**row, "trial": trial.get("trial"),
                                                         "trial_exception": trial.get("exception")})
    reports = []
    for group, rows in groups.items():
        key = json.loads(group)
        planned = set(range(2 if key["layout_sampling"] == SEEDED_PAIR else NATIVE_EPISODES))
        by_task = defaultdict(list)
        for row in rows:
            by_task[row["evaluation"]["task_id"]].append(row)
        tasks, accepted = [], []
        for task_id, episodes in sorted(by_task.items()):
            valid = [e for e in episodes if accepted_episode(e)]
            keys = [e["evaluation"]["layout_slot"] for e in valid]
            duplicates = any(n > 1 for n in Counter(keys).values())
            layouts = [native_layout(e) for e in valid]
            distinct_layouts = len(set(layouts)) == len(planned) and all(None not in key for key in layouts)
            complete = len(valid) == len(planned) and set(keys) == planned and not duplicates and distinct_layouts
            if complete:
                accepted.extend(valid)
            tasks.append({"task_id": task_id, "dimension": episodes[0]["evaluation"]["dimension"],
                          "complete": complete, "observed": len(episodes), "valid": len(valid),
                          "excluded_sessions": len(episodes) - len(valid),
                          "duplicate_episode_keys": duplicates,
                          "distinct_native_layouts": distinct_layouts,
                          "pending_episode_keys": sorted(planned - set(keys)),
                          "sr": 100 * mean(e["success"] for e in valid) if complete else None,
                          "score": mean(e["score"] for e in valid) if complete else None,
                          "termination_counts": dict(Counter(e.get("reason") for e in valid)),
                          "resources": resources(valid) if complete else None})
        dimensions = []
        for dimension, expected in DIMENSIONS.items():
            selected = [t for t in tasks if t["dimension"] == dimension]
            complete = len(selected) == expected and all(t["complete"] for t in selected)
            dimensions.append({"dimension": dimension, "expected_tasks": expected,
                               "complete_tasks": sum(t["complete"] for t in selected), "complete": complete,
                               "sr": mean(t["sr"] for t in selected) if complete else None,
                               "score": mean(t["score"] for t in selected) if complete else None,
                               "resources": resources([r for r in accepted
                                   if r["evaluation"]["dimension"] == dimension]) if complete else None})
        complete = len(tasks) == sum(DIMENSIONS.values()) and all(d["complete"] for d in dimensions)
        # RoboDojo's Agent Track: means over its four dimensions, complete without Open.
        track = [d for d in dimensions if d["dimension"] in AGENT_TRACK]
        scored = all(d["complete"] for d in track)
        reports.append({**key, "complete": complete,
                        "accounting": "successful-responses-in-accepted-sessions",
                        "expected_episodes": sum(DIMENSIONS.values()) * len(planned),
                        "observed_episodes": len(rows),
                        "accepted_episodes": sum(accepted_episode(r) for r in rows),
                        "excluded_sessions": sum(not accepted_episode(r) for r in rows),
                        "sr": mean(d["sr"] for d in dimensions) if complete else None,
                        "score": mean(d["score"] for d in dimensions) if complete else None,
                        "agent_track": {"dimensions": list(AGENT_TRACK), "complete": scored,
                                        "sr": mean(d["sr"] for d in track) if scored else None,
                                        "score": mean(d["score"] for d in track) if scored else None},
                        "tasks": tasks, "dimensions": dimensions,
                        "resources": resources(accepted) if complete else None})
    return reports
