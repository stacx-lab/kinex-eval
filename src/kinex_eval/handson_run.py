"""Run independent Harbor attempts in HandsOn candidate order, parallel across tasks."""

import fcntl
import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue

from .io import identity, read_json, write_json
from .task_harness.handson import PROTOCOL, TRACKS, public_seed, validate_overrides
from .usage import counters, load_usage, resources

ATTEMPTS = 3
MANIFEST = "handson-plan.json"


def run(config, protocols, variables, unsets, devices, launch, dry_run, *, options):
    validate_overrides(options)
    tracks = {p["episode_specs"][0]["evaluation"]["track"] for p in protocols}
    if len(tracks) != 1 or any(p["episodes"] != 1 for p in protocols):
        raise ValueError("Run one HandsOn track at a time")
    # Only the owner can resolve aliases against the prepared simulator. Bind resume to the request.
    configurations = {options.get("config", p["episode_specs"][0].get("configuration")) for p in protocols}
    if len(configurations) != 1:
        raise ValueError("Run one HandsOn simulator configuration at a time")
    track = tracks.pop()
    tasks = {}
    plans = []
    for task, protocol in zip(config["tasks"], protocols, strict=True):
        plan = protocol["episode_specs"][0]["evaluation"]
        if plan["task"] in tasks:
            raise ValueError("Duplicate HandsOn task")
        tasks[plan["task"]] = task
        plans.append(plan)
    agent = config["agents"][0]
    # Bind resume to the same agent settings and generated owner/agent images.
    # Do not copy credentials or agent configuration into the suite manifest.
    images = [(Path(t["path"]) / "environment/docker-compose.yaml").read_text() for t in config["tasks"]]
    if len(set(images)) != 1:
        raise ValueError("HandsOn tasks must share one prepared environment")
    manifest = {"protocol": PROTOCOL, "track": track, "model": agent["model_name"],
                "host": agent["kwargs"].get("host", "pi"), "attempt_limit": ATTEMPTS,
                "source_identities": protocols[0]["episode_specs"][0].get("source_identities", {}),
                "settings_sha256": identity([agent, images[0], protocols]), "tasks": plans,
                "sim_configuration": configurations.pop(), "experimental": True}
    if dry_run:
        return {**manifest, "planned": sum(p["trials"] for p in plans),
                "devices": devices, "slots_per_device": config["n_concurrent_trials"],
                "scheduling": "ordered candidates per task",
                "candidates": {p["task"]: [public_seed(p["task"], i) for i in range(p["max_candidates"])]
                               for p in plans}}
    root = Path(config["jobs_dir"]) / config["job_name"]
    pending = Queue()
    for plan in plans:
        pending.put(plan)

    def worker(device):
        def start(plan, candidate, directory):
            owner = directory / "owner"
            owner.mkdir(parents=True)
            write_json(owner / "request.json", {"task": plan["task"], "candidate": candidate})
            job = {**config, "jobs_dir": str(directory), "job_name": "harbor",
                   "tasks": [tasks[plan["task"]]], "n_concurrent_trials": 1}
            env = {**variables, "KINEX_EVAL_GPU": device[5:], "KINEX_EVAL_HANDSON": str(owner)}
            started = time.monotonic()
            result = launch(job, env, unsets, ())
            write_json(directory / "attempt.json", {
                "device": device, "candidate": candidate, "seed": public_seed(plan["task"], candidate),
                "returncode": result["returncode"], "wall_seconds": round(time.monotonic() - started, 2)})

        while True:
            try:
                plan = pending.get_nowait()
            except Empty:
                return
            collect_task(root, plan, start)

    root.mkdir(parents=True, exist_ok=True)
    with (root / ".handson.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (root / MANIFEST).exists():
            if read_json(root / MANIFEST) != manifest:
                raise ValueError("HandsOn plan or system changed. Choose a new job name")
        elif any(p.name != ".handson.lock" for p in root.iterdir()):
            raise ValueError("Job exists without a HandsOn manifest")
        else:
            write_json(root / MANIFEST, manifest)
        workers = devices * config["n_concurrent_trials"]
        with ThreadPoolExecutor(max_workers=min(len(tasks), len(workers))) as pool:
            list(pool.map(worker, workers))
        summary = summarize(root)
        write_json(root / "handson-summary.json", summary)
    return {"jobs": str(root), "returncode": int(summary["scored"] != summary["planned"]), **summary}


def decision(directory, evaluation):
    """Only reset rejection from the owner at launch can release the trial slot."""
    failure = directory / "owner/launch-error.json"
    if failure.is_file():
        receipt = read_json(failure)
        if receipt["evaluation"] == evaluation and receipt["reset_rejected"] is True:
            return {"status": "reset_rejected", "reason": receipt["error"]}
        return None
    results = list((directory / "harbor").glob("*/result.json"))
    if len(results) != 1:
        return None
    result = read_json(results[0])
    steps = result.get("step_results") or []
    if (result.get("exception_info") or len(steps) != 1 or steps[0].get("exception_info")
            or not (steps[0].get("agent_execution") or {}).get("finished_at")):
        return None
    path = results[0].parent / "steps/episode_01/verifier/episode.json"
    if not path.is_file():
        return None
    episode = read_json(path)
    if (episode.get("valid") is True and episode.get("evaluation") == evaluation
            and type(episode.get("success")) is bool):
        usage = load_usage(path.parent.parent / "agent")
        return {"status": "scored", "success": episode["success"], "steps": episode["steps"],
                "usage": counters(usage, steps[0].get("agent_result") or {}),
                "cost_kind": ((usage or {}).get("cost") or {}).get("kind"),
                "reason": episode["reason"]}
    return None


def collect_task(root, plan, start=None):
    """One ordered walk for execution, resume and offline scoring. Errors hold a slot."""
    name = plan["task"]
    trial, rows = 0, []
    for candidate in range(plan["max_candidates"]):
        if trial == plan["trials"]:
            break
        seed = public_seed(name, candidate)
        evaluation = {**plan, "candidate": candidate, "seed": seed}
        attempts, used, outcome = 0, 0, None
        while used < ATTEMPTS:
            directory = root / name / f"candidate-{candidate:03}" / f"attempt-{attempts + 1:02}"
            if not directory.exists():
                if start is None:
                    break
                start(plan, candidate, directory)
            attempts += 1
            outcome = decision(directory, evaluation)
            if outcome:
                break
            # A runner interrupted before recording an exit preserves its evidence
            # and does not consume a retry on resume.
            used += (directory / "attempt.json").is_file()
        rejected = outcome and outcome["status"] == "reset_rejected"
        rows.append({"task": name, "trial": None if rejected else trial, "candidate": candidate,
                     "seed": seed, "attempts": attempts, **(outcome or {"status": "missing"})})
        if not rejected:
            trial += 1
    for index in range(trial, plan["trials"]):
        rows.append({"task": name, "trial": index, "candidate": None, "seed": None,
                     "attempts": 0, "status": "missing", "reason": "candidate budget exhausted"})
    return rows


def macro(tasks):
    if not tasks:
        return None
    rates = [t["successes"] / t["planned"] for t in tasks]
    mean = sum(rates) / len(tasks)
    variance = sum(p * (1 - p) / t["planned"] for p, t in zip(rates, tasks)) / len(tasks)**2
    half = 1.96 * math.sqrt(variance)
    return {"tasks": len(tasks), "planned": sum(t["planned"] for t in tasks),
            "successes": sum(t["successes"] for t in tasks),
            "rate": round(mean, 6), "percent": round(mean * 100, 2),
            "ci95_percent": [round(max(0, mean - half) * 100, 2), round(min(1, mean + half) * 100, 2)]}


def summarize(root):
    manifest = read_json(root / MANIFEST)
    tasks, records = [], []
    for plan in manifest["tasks"]:
        rows = collect_task(root, plan)
        records.extend(rows)
        successes = sum(row.get("success") is True for row in rows)
        tasks.append({"task": plan["task"], "suite": plan["suite"], "planned": plan["trials"],
                      "successes": successes, "rate": round(successes / plan["trials"], 6),
                      "scored": sum(row["status"] == "scored" for row in rows),
                      "reset_rejected": sum(row["status"] == "reset_rejected" for row in rows)})
    track = manifest["track"]
    suites = {suite: macro([t for t in tasks if t["suite"] == suite])
              for suite in ("core", "transfer") if any(t["suite"] == suite for t in tasks)}
    counts = {key: sum(t[key] for t in tasks) for key in ("planned", "scored", "successes", "reset_rejected")}
    scored = [r for r in records if r["status"] == "scored"]
    return {**manifest, **counts, "name": root.name, "tasks": tasks, "suites": suites,
            "resources": resources(scored) if scored else None,
            "missing": counts["planned"] - counts["scored"],
            "full_track": counts["planned"] == sum(n * k for n, k in zip(TRACKS[track], (50, 16))),
            "overall": macro(tasks) if track != "single_task" else None, "results": records}
