#!/usr/bin/env python3
"""Score a run of RC300-MinEpisodes from rsi ledgers.

    score.py ROOT_OR_LEDGER... [--benchmark benchmark.json] [--json OUT]

ROOT is an rsi root (it contains .rsi/trials.json) or a trials.json file; several may be given (a run spread over hosts).
Only trials of the benchmark's tasks count. A scored trial is `completed` with a valid verifier verdict; an episode counts
when the agent acted in it (elapsed > 0). E300 is the number of episodes, in order of episode end time over all scored
trials, at the moment the last task obtains its first success. Prints the summary and writes the full result as JSON."""
import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

FAR = datetime.max.replace(tzinfo=timezone.utc)


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def load_trials(paths):
    out = []
    for p in paths:
        p = Path(p)
        f = p if p.is_file() else p / ".rsi/trials.json"
        for t in json.loads(f.read_text()):
            t["_source"] = str(p)
            out.append(t)
    return out


def episodes(trial):
    """The trial's episodes in order: index, whether the agent acted, success, end time (start + cumulative elapsed)."""
    r = trial.get("result") or {}
    start, end = ts(trial.get("startedAt")), ts(trial.get("endedAt"))
    cum, out = 0, []
    for i, s in enumerate(r.get("steps") or []):
        el = s.get("elapsedS") or 0
        cum += el
        at = (start + timedelta(seconds=cum)) if start else end
        if end and at and at > end:
            at = end
        out.append({"index": i + 1, "ran": s.get("status") not in (None, "not_run") and el > 0, "success": bool(s.get("completed")), "at": at})
    return out


def score(trials, bench):
    task_set = {t["id"] for t in bench["tasks"]}
    trials = [t for t in trials if (t.get("task") or {}).get("id") in task_set]
    scored = [t for t in trials if t.get("status") == "completed" and (t.get("result") or {}).get("verifierValid")]
    ids = {id(t) for t in scored}
    voided = [t for t in trials if t.get("status") not in ("queued", "running") and id(t) not in ids]
    running = [t for t in trials if t.get("status") in ("queued", "running")]

    events = []  # every episode that ran in a scored trial, in time order
    for t in scored:
        for e in episodes(t):
            if e["ran"]:
                events.append((e["at"] or FAR, t["task"]["id"], e["success"], t.get("label") or "", t["id"]))
    events.sort(key=lambda x: (x[0], x[4]))
    solved, first, curve, e_all = set(), {}, [], None
    for n, (at, task, ok, label, tid) in enumerate(events, 1):
        if ok and task not in solved:
            solved.add(task)
            first[task] = n
            curve.append({"episodes": n, "solved": len(solved), "task": task, "at": at.isoformat() if at != FAR else None})
            if len(solved) == len(task_set):
                e_all = n
    budgets = sorted(set(bench["metric"].get("report_at_budgets", [300, 600, 900, 1200, 1761])))
    by_label = defaultdict(Counter)
    for t in scored:
        eps = [e for e in episodes(t) if e["ran"]]
        c = by_label[t.get("label") or ""]
        c["trials"] += 1
        c["episodes"] += len(eps)
        c["successes"] += int(any(e["success"] for e in eps))
    voided_eps = sum(1 for t in voided for e in episodes(t) if e["ran"])
    unsolved = sorted(task_set - solved)
    per_task = Counter(task for _, task, *_ in events)
    return {
        "benchmark": f"{bench['name']} {bench['version']}",
        "tasks": len(task_set),
        "solved": len(solved),
        "E300": e_all,
        "complete": e_all is not None,
        "episodes_scored": len(events),
        "trials_scored": len(scored),
        "voided_trials": len(voided),
        "voided_episodes": voided_eps,
        "valid_voided_share": (voided_eps <= 0.05 * (e_all or len(events))) if events else None,
        "running_trials": len(running),
        "solved_at_budget": {str(b): sum(1 for n in first.values() if n <= b) for b in budgets},
        "by_label": {k: dict(v) for k, v in sorted(by_label.items())},
        "episodes_on_unsolved": sum(per_task[t] for t in unsolved),
        "unsolved": unsolved,
        "curve": curve,
        "first_success_episode": dict(sorted(first.items())),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources", nargs="+")
    ap.add_argument("--benchmark", default=str(Path(__file__).with_name("benchmark.json")))
    ap.add_argument("--json")
    a = ap.parse_args()
    bench = json.loads(Path(a.benchmark).read_text())
    result = score(load_trials(a.sources), bench)
    print(f"{result['benchmark']}: solved {result['solved']}/{result['tasks']}; "
          + (f"E300 = {result['E300']} episodes" if result["complete"] else f"incomplete: {result['episodes_scored']} episodes scored so far")
          + f" ({result['trials_scored']} trials; voided {result['voided_trials']} trials / {result['voided_episodes']} episodes; running {result['running_trials']})")
    print("solved@budget: " + ", ".join(f"{b}: {n}" for b, n in result["solved_at_budget"].items()))
    for label, c in result["by_label"].items():
        print(f"  {label or '(no label)':10s} trials {c['trials']:4d} successes {c['successes']:4d} episodes {c['episodes']:4d}")
    if result["unsolved"]:
        print(f"unsolved {len(result['unsolved'])} ({result['episodes_on_unsolved']} episodes on them): " + " ".join(t.replace("task11-", "") for t in result["unsolved"]))
    if a.json:
        Path(a.json).write_text(json.dumps(result, indent=1) + "\n")
        print(f"written {a.json}")


if __name__ == "__main__":
    main()
