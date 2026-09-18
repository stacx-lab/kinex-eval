"""Combine Harbor usage with owner-verified per-episode outcomes."""

import json
from datetime import datetime
from pathlib import Path

from .io import read_json, write_json


def duration(timing):
    if not timing or not timing.get("started_at") or not timing.get("finished_at"):
        return None
    return (datetime.fromisoformat(timing["finished_at"]) -
            datetime.fromisoformat(timing["started_at"])).total_seconds()


def summarize(jobs, out=None):
    trials = []
    for path in sorted(Path(jobs).rglob("result.json")):
        result = read_json(path)
        if not isinstance(result, dict) or "trial_name" not in result:
            continue
        steps = []
        for step in result.get("step_results") or []:
            name = step["step_name"]
            episode = path.parent / "steps" / name / "verifier/episode.json"
            measured = read_json(episode) if episode.exists() else {"valid": False, "success": None}
            usage = step.get("agent_result") or {}
            steps.append({**measured, "step": name,
                          "evidence_valid": measured["valid"],
                          "valid": measured["valid"] and not step.get("exception_info"),
                          "wall_time_sec": duration(step.get("agent_execution")),
                          "usage": {key: usage.get(key) for key in (
                              "n_input_tokens", "n_output_tokens", "n_cache_tokens", "cost_usd")},
                          "usage_source": "Harbor agent_result", "exception": step.get("exception_info")})
        rewards = (result.get("verifier_result") or {}).get("rewards", {}) or {}
        planned = {s.get("planned_episodes") for s in steps}
        complete = len(planned) == 1 and next(iter(planned), None) == len(steps)
        trials.append({"task": result["task_name"], "trial": result["trial_name"],
                       "agent": result.get("agent_info"), "reward": rewards.get("reward"),
                       "complete": complete,
                       "valid": bool(steps) and complete and all(s["valid"] for s in steps)
                                and not result.get("exception_info"),
                       "episodes": steps, "exception": result.get("exception_info")})
    curve = []
    groups = {}
    for trial in trials:
        key = json.dumps(trial["agent"], sort_keys=True)
        groups.setdefault(key, []).extend(trial["episodes"])
    for key, episodes in groups.items():
        for index in sorted({e["episode"] for e in episodes if e.get("episode")}):
            rows = [e for e in episodes if e.get("episode") == index]
            valid = [e for e in rows if e["valid"]]
            curve.append({"agent": json.loads(key), "episode": index,
                          "valid": len(valid), "observed": len(rows),
                          "success_rate": sum(e["success"] for e in valid) / len(valid) if valid else None})
    report = {"schema": "rlebench/report/1", "trials": trials, "learning_curve": curve,
              "valid_trials": sum(t["valid"] for t in trials), "total_trials": len(trials)}
    destination = Path(out or jobs)
    write_json(destination / "summary.json", report)
    lines = ["# Evaluation report", "", f"Valid trials: {report['valid_trials']}/{len(trials)}", "",
             "| Task | Agent | Reward | Valid |", "|---|---|---:|---|"]
    for trial in trials:
        lines.append(f"| {trial['task']} | {(trial['agent'] or {}).get('name', 'unknown')} | "
                     f"{trial['reward']} | {trial['valid']} |")
    (destination / "report.md").write_text("\n".join(lines) + "\n")
    return report
