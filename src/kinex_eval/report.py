"""Combine Harbor usage with owner-verified per-episode outcomes."""

import json
import re
from datetime import datetime
from pathlib import Path

from . import handson_run
from .activity import load_activity
from .io import read_json, write_json
from .robocasa_report import summarize_robocasa
from .robodojo_report import summarize_robodojo
from .usage import counters, load_usage, resources


def duration(timing):
    if not timing or not timing.get("started_at") or not timing.get("finished_at"):
        return None
    return (datetime.fromisoformat(timing["finished_at"]) -
            datetime.fromisoformat(timing["started_at"])).total_seconds()


def execution_status(step, directory):
    exception = step.get("exception_info")
    if not exception:
        return {"status": "finished" if (step.get("agent_execution") or {}).get("finished_at")
                else "unknown", "reason": None}
    text = str(exception)
    log = directory / "agent/kinex.log"
    if log.is_file():
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 65536))
            output = stream.read().decode("utf-8", errors="replace")
            text += "\n".join(line for line in output.splitlines()
                              if line.startswith(("error:", "Error:", "kinex-eval Kinex:"))
                              or re.match(r"^[45][0-9]{2}:", line))
    trace = directory / "agent/trace.json"
    if trace.is_file():
        text += "\n".join(str(message.get("errorMessage", ""))
                          for message in read_json(trace).get("messages", []))
    reason = "process_error"
    if "usage_limit_reached" in text:
        reason = "provider_usage_limit"
    elif "rate_limit_exceeded" in text:
        reason = "provider_rate_limit"
    elif "AgentTimeoutError" in text:
        reason = "agent_timeout"
    return {"status": "interrupted", "reason": reason}


def agent_label(agent):
    info = agent or {}
    return info.get("host") or info.get("name", "unknown")


def score_text(value):
    return "–" if value is None else f"{value:.2f}"


def summarize(jobs, out=None):
    trials = []
    for path in sorted(Path(jobs).rglob("result.json")):
        result = read_json(path)
        if not isinstance(result, dict) or "trial_name" not in result:
            continue
        steps = []
        agent = result.get("agent_info")
        for step in result.get("step_results") or []:
            name = step["step_name"]
            directory = path.parent / "steps" / name
            model_path = directory / "agent/effective-model.json"
            config = read_json(model_path) if model_path.is_file() else {}
            if config.get("host"):
                agent = {**(agent or {}), "host": config["host"]}
            episode = directory / "verifier/episode.json"
            measured = read_json(episode) if episode.exists() else {"valid": False, "success": None}
            protocol_path = directory / "verifier/protocol.json"
            # The kinex-sim configuration the episode ran (None: the standard devices), e.g. a library version.
            measured["sim_configuration"] = None
            if protocol_path.is_file():
                protocol = read_json(protocol_path)
                index = measured.get("episode", int(name.removeprefix("episode_"))) - 1
                specs = protocol.get("episode_specs", [])
                if 0 <= index < len(specs):
                    measured["sim_configuration"] = specs[index].get("configuration")
            if protocol_path.is_file() and "evaluation" not in measured:
                index = measured.get("episode", int(name.removeprefix("episode_"))) - 1
                if 0 <= index < len(protocol.get("episode_specs", [])):
                    episode_spec = protocol["episode_specs"][index]
                    if protocol.get("version") == "independent-evaluation-v1":
                        measured.update(protocol=protocol["version"], task_id=episode_spec["task"]["id"],
                                        seed=episode_spec["seed"],
                                        scene_split=(episode_spec.get("scene") or {}).get("split"))
                    evaluation = episode_spec.get("evaluation")
                    if evaluation:
                        measured["evaluation"] = evaluation
            usage = step.get("agent_result") or {}
            execution = execution_status(step, directory)
            details = load_usage(directory / "agent")
            if details is None:
                details = (usage.get("metadata") or {}).get("token_usage")
            counts = counters(details, usage)
            native = {"evidence_valid": measured.get("valid") is True,
                      "success": measured.get("success") if measured.get("valid") is True else None,
                      "termination": measured.get("reason"), "steps": measured.get("steps")}
            attribution = ("invalid_native_evidence" if not native["evidence_valid"] else
                           "episode_transition_failure" if measured.get("transition_valid") is False else
                           "execution_interruption" if execution["status"] == "interrupted" else
                           "native_success" if native["success"] else "native_unsuccessful")
            steps.append({**measured, "step": name,
                          **({"evaluation_config": config} if config else {}),
                          "evidence_valid": measured["valid"],
                          "valid": measured["valid"] and measured.get("transition_valid", True)
                                   and not step.get("exception_info"),
                          "wall_time_sec": duration(step.get("agent_execution")),
                          "usage": counts, "usage_details": details,
                          "call_activity": load_activity(directory / "agent"),
                          "model_response_count": details.get("response_count") if details else None,
                          "usage_source": details.get("source") if details else "Harbor agent_result",
                          "execution": execution, "native": native,
                          "failure_attribution": {"classification": attribution,
                              "physical_cause": None,
                              "physical_cause_evidence": None},
                          "exception": step.get("exception_info")})
        rewards = (result.get("verifier_result") or {}).get("rewards", {}) or {}
        planned = {s.get("planned_episodes") for s in steps}
        complete = len(planned) == 1 and next(iter(planned), None) == len(steps)
        trials.append({"task": result["task_name"], "trial": result["trial_name"],
                       "agent": agent, "reward": rewards.get("reward"),
                       "complete": complete,
                       "valid": bool(steps) and complete and all(s["valid"] for s in steps)
                                and not result.get("exception_info"),
                       "episodes": steps, "exception": result.get("exception_info")})
    curve = []
    groups = {}
    independent = {}
    for trial in trials:
        key = json.dumps(trial["agent"], sort_keys=True)
        for episode in trial["episodes"]:
            if episode.get("protocol") == "independent-evaluation-v1":
                # Each kinex-sim configuration (e.g. a library version) is a separate cohort of the same tasks.
                independent.setdefault((key, episode.get("sim_configuration")), []).append(episode)
            elif "evaluation" not in episode:
                groups.setdefault(key, []).append(episode)
    for key, episodes in groups.items():
        for index in sorted({e["episode"] for e in episodes if e.get("episode")}):
            rows = [e for e in episodes if e.get("episode") == index]
            valid = [e for e in rows if e["valid"]]
            native_valid = [e for e in rows if e["evidence_valid"]]
            curve.append({"agent": json.loads(key), "episode": index,
                          "valid": len(valid), "observed": len(rows),
                          "evidence_valid": len(native_valid),
                          "native_denominator_count": len(native_valid),
                          "native_success_rate": sum(e["success"] for e in native_valid)
                              / len(native_valid) if native_valid else None,
                          "execution_interrupted": sum(e["execution"]["status"] == "interrupted"
                                                        for e in rows),
                          "denominator": "native-valid episodes with valid transition and without agent exception",
                          "success_rate": sum(e["success"] for e in valid) / len(valid) if valid else None})
    report = {"schema": "kinex-eval/report/1", "trials": trials, "learning_curve": curve,
              "learning_curve_interpretation": "Descriptive; changing initial states and retained resources can both affect episode order.",
              "valid_trials": sum(t["valid"] for t in trials), "total_trials": len(trials)}
    by_host = {}
    for trial in trials:
        for episode in trial["episodes"]:
            config = episode.get("evaluation_config", {})
            if (episode["valid"] and not trial["exception"] and episode["execution"]["status"] == "finished"
                    and config.get("host")):
                key = config["host"], config.get("model"), config.get("effort"), config.get("service_tier")
                by_host.setdefault(key, []).append(episode)
    report["usage_by_host"] = [
        {"host": host, "model": model, "effort": effort, "service_tier": tier, **resources(rows)}
        for (host, model, effort, tier), rows in by_host.items()]
    if independent:
        report["independent_evaluation"] = []
        for (key, configuration), episodes in independent.items():
            valid = [e for e in episodes if e["valid"]]
            pairs = [(e["task_id"], e["seed"]) for e in episodes]
            duplicated = len(pairs) != len(set(pairs))
            report["independent_evaluation"].append({
                "agent": json.loads(key), "sim_configuration": configuration,
                "observed": len(episodes), "valid": len(valid),
                "distinct_tasks": len({task for task, _ in pairs}), "duplicate_task_seeds": duplicated,
                "success_rate": sum(e["success"] for e in valid) / len(valid)
                    if valid and not duplicated else None,
                "denominator": "Observed valid independent episodes; incomplete cohorts are partial results.",
            })
    handson = [handson_run.summarize(path.parent) for path in sorted(Path(jobs).rglob(handson_run.MANIFEST))]
    if handson:
        report["handson"] = handson
    robodojo = summarize_robodojo(trials)
    if robodojo:
        report["robodojo"] = robodojo
    robocasa = summarize_robocasa(trials)
    if robocasa:
        report["robocasa365"] = robocasa
    destination = Path(out or jobs)
    write_json(destination / "summary.json", report)
    lines = ["# Evaluation report", "", f"Valid trials: {report['valid_trials']}/{len(trials)}", "",
             "| Task | Agent | Reward | Valid |", "|---|---|---:|---|"]
    for trial in trials:
        lines.append(f"| {trial['task']} | {agent_label(trial['agent'])} | "
                     f"{trial['reward']} | {trial['valid']} |")
    if by_host:
        lines.extend(["", "## Usage in completed, valid episodes", "",
                      "Input includes cache reads and writes. Output includes reasoning. "
                      "Missing totals indicate incomplete coverage. USD estimates exclude subscription fees.", "",
                      "| Host | Model | Effort | Episodes | Fresh | Cache read | Cache write | Output | Reasoning | Total | USD |",
                      "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
        for group in report["usage_by_host"]:
            totals = [group[k]["total"] for k in (
                "n_fresh_input_tokens", "n_cache_read_tokens", "n_cache_write_tokens",
                "n_output_tokens", "n_reasoning_tokens", "n_total_tokens", "cost_usd")]
            cells = ["–" if v is None else f"{v:.6f}" if isinstance(v, float) else str(v) for v in totals]
            lines.append(f"| {group['host']} | {group['model']} | {group['effort'] or 'default'} | "
                         f"{group['episodes']} | " + " | ".join(cells) + " |")
    if handson:
        lines.extend(["", "## HandsOn", "",
                      "Task means use all planned trials. Missing outcomes count as failures. "
                      "Reset rejections do not occupy a trial. Subset rates cover only the selected tasks.", "",
                      "| Run | Trial plan | Requested configuration | Scope | Scored / planned | Rejected | Core (%) | Transfer (%) | Overall (%) |",
                      "|---|---|---|---|---:|---:|---:|---:|---:|"])
        for group in handson:
            rates = [group["suites"].get(key) for key in ("core", "transfer")] + [group["overall"]]
            configuration = group.get("sim_configuration") or "simulator default"
            if group.get("experimental"):
                configuration += " (experimental)"
            lines.append(f"| {group['name']} | {group['track']} | {configuration} | "
                         f"{'full' if group['full_track'] else 'subset'} | "
                         f"{group['scored']}/{group['planned']} | {group['reset_rejected']} | "
                         + " | ".join(str(rate["percent"]) if rate else "–" for rate in rates) + " |")
    if independent:
        lines.extend(["", "## Independent evaluation", "",
                      "Rates cover observed valid episodes. Incomplete cohorts are partial results; "
                      "duplicate task/seed pairs are not scored.", "",
                      "| Agent | Configuration | Distinct tasks | Valid / observed | Success rate |",
                      "|---|---|---:|---:|---:|"])
        for group in report["independent_evaluation"]:
            lines.append(f"| {agent_label(group['agent'])} | "
                         f"{group['sim_configuration'] or 'standard'} | {group['distinct_tasks']} | "
                         f"{group['valid']}/{group['observed']} | {group['success_rate']} |")
    if robodojo:
        lines.extend(["", "## RoboDojo", "",
                      "SR and Score are task means, then unweighted means over the five dimensions; the Agent "
                      "Track's are over Generalization, Precision, Long-Horizon and Memory, without Open. "
                      "Incomplete or duplicated cohorts remain unscored. Interrupted sessions must be rerun. "
                      "Missing resource measurements do not invalidate scores.", "",
                      "| Agent | Configuration | Dimension | Complete tasks | SR (%) | Score |",
                      "|---|---|---|---:|---:|---:|"])
        for group in robodojo:
            host = agent_label(group["agent"])
            for dimension in group["dimensions"]:
                lines.append(f"| {host} | "
                             f"{group.get('sim_configuration') or 'standard'} | {dimension['dimension']} | "
                             f"{dimension['complete_tasks']}/{dimension['expected_tasks']} | "
                             f"{score_text(dimension['sr'])} | {score_text(dimension['score'])} |")
            track = group["agent_track"]
            lines.append(f"| {host} | "
                         f"{group.get('sim_configuration') or 'standard'} | Agent Track | "
                         f"{sum(d['complete'] for d in group['dimensions'] if d['dimension'] in track['dimensions'])}"
                         f"/{len(track['dimensions'])} dimensions | {score_text(track['sr'])} | {score_text(track['score'])} |")
        lines.extend(["", "### RoboDojo tasks", "",
                      "| Host | Model | Task | Valid / observed | SR (%) | Score |",
                      "|---|---|---|---:|---:|---:|"])
        for group in robodojo:
            model = (group.get("configuration") or {}).get("model", "unknown")
            for task in group["tasks"]:
                lines.append(f"| {agent_label(group['agent'])} | {model} | {task['task_id']} | "
                             f"{task['valid']}/{task['observed']} | {score_text(task['sr'])} | "
                             f"{score_text(task['score'])} |")
    if robocasa:
        lines.extend(["", "## RoboCasa365 leaderboard", "",
                      "Success (%) per split is the mean of its target tasks' rates over valid episodes; Overall "
                      "weights the splits by their 18/16/16 tasks. Leaderboard fields need every target task with "
                      "the same number of valid episodes, no repeated seed, in the pretraining kitchens.", "",
                      "| Agent | Configuration | Kitchens | Episodes per task | Valid / observed | Atomic-Seen | "
                      "Composite-Seen | Composite-Unseen | Overall | Leaderboard fields |",
                      "|---|---|---|---|---:|---:|---:|---:|---:|---|"])
        for group in robocasa:
            rates = [group["splits"][split]["success"] for split in ("atomic_seen", "composite_seen",
                                                                     "composite_unseen")]
            lines.append(f"| {agent_label(group['agent'])} | "
                         f"{group['sim_configuration'] or 'standard'} | {group['kitchens']} | "
                         f"{', '.join(map(str, group['episodes_per_task']))} | {group['valid']}/{group['observed']} | "
                         + " | ".join("–" if rate is None else f"{rate:.1f}" for rate in rates)
                         + f" | {'–' if group['overall'] is None else group['overall']} | "
                         f"{'yes' if 'leaderboard' in group else 'no'} |")
    lines.extend(["", "Native evidence validity, native success, and agent execution are reported "
                  "separately. A provider interruption does not imply a physical failure cause. "
                  "Reasoning tokens are a subset of output tokens; cached tokens are a subset "
                  "of input tokens. Missing usage fields remain unknown.", "",
                  "| Trial / Episode | Native success | Evidence valid | Execution | Native steps |",
                  "|---|---|---|---|---:|"])
    for trial in trials:
        for episode in trial["episodes"]:
            lines.append(f"| {trial['trial']} / {episode['step']} | "
                         f"{episode['native']['success']} | {episode['evidence_valid']} | "
                         f"{episode['execution']['status']} "
                         f"{episode['execution']['reason'] or ''} | {episode.get('steps')} |")
    (destination / "report.md").write_text("\n".join(lines) + "\n")
    return report
