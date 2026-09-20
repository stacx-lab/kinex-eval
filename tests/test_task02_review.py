"""Review status must not turn missing or invalid evidence into successes."""

import json
import subprocess
import sys
from pathlib import Path


def test_review_groups_pending_and_invalid_native_evidence(tmp_path):
    jobs = [{"name": f"{agent}-{task}", "task_id": task, "agent": agent,
             "instruction": f"Native task {task}", "status": "queued"}
            for agent in ("kinex", "codex") for task in (5, 6, 9)]
    jobs[0]["status"] = "process_failed"
    campaign = {"jobs": jobs, "seeds": [0, 1, 2], "model": "openai/gpt-6-astra",
                "status": "running"}
    (tmp_path / "campaign.json").write_text(json.dumps(campaign))
    trial = tmp_path / "jobs" / jobs[0]["name"] / "trial"
    verifier = trial / "steps/episode_01/verifier"
    verifier.mkdir(parents=True)
    (trial / "trial.log").touch()
    (trial / "exception.txt").write_text("Infrastructure error")
    (verifier / "episode.json").write_text(json.dumps({"valid": False, "success": True}))
    script = Path(__file__).resolve().parents[1] / "tasks/task02/dev/review.py"
    subprocess.run([sys.executable, str(script), str(tmp_path)], check=True, capture_output=True)
    data = json.loads((tmp_path / "web/data.json").read_text())
    assert len(data["episodes"]) == 18 and not data["complete"]
    assert len({row["id"] for row in data["episodes"]}) == 18
    assert "Native evidence invalid" in data["episodes"][0]["errors"]
    assert data["episodes"][1]["status"] == "not_run_or_missing_evidence"
    assert data["episodes"][1]["process_exception"] == "Infrastructure error"
    assert all(row["verdict"] is None for row in data["episodes"][1:])
    assert not list((tmp_path / "web").rglob("evidence.tar.gz"))


def test_review_reads_step_exception_even_when_trial_succeeded(tmp_path):
    jobs = [{"name": "kinex-9", "task_id": 9, "agent": "kinex",
             "instruction": "Native task 9", "status": "process_finished"}]
    (tmp_path / "campaign.json").write_text(json.dumps({
        "jobs": jobs, "seeds": [0, 1, 2], "model": "openai/gpt-6-astra", "status": "finished"}))
    trial = tmp_path / "jobs/kinex-9/trial"
    agent = trial / "steps/episode_03/agent"
    agent.mkdir(parents=True)
    (trial / "trial.log").touch()
    (agent / "kinex.log").write_text('error: openai request failed (429): usage_limit_reached')
    (trial / "result.json").write_text(json.dumps({"exception_info": None, "step_results": [
        {"step_name": "episode_02", "exception_info": None,
         "agent_execution": {"finished_at": "2026-09-20T19:15:16Z"}},
        {"step_name": "episode_03", "exception_info": {"exception_message": "Kinex exited 1"},
         "agent_execution": {"finished_at": "2026-09-20T19:34:25Z"}}]}))
    script = Path(__file__).resolve().parents[1] / "tasks/task02/dev/review.py"
    subprocess.run([sys.executable, str(script), str(tmp_path)], check=True, capture_output=True)
    rows = json.loads((tmp_path / "web/data.json").read_text())["episodes"]
    assert rows[1]["execution"]["status"] == "finished"
    assert rows[2]["execution"]["status"] == "interrupted"
    assert rows[2]["execution"]["reason"] == "usage_limit_reached"
