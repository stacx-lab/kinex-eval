"""HandsOn protocol fixtures use Kinex-Sim's catalog and require no simulator installation."""

import hashlib
import json
import os
from pathlib import Path

import pytest
import yaml
from kinex_sim.catalog import tasks

from kinex_eval import family_loader, handson_run, runner
from kinex_eval.io import read_json, write_json
from kinex_eval.report import summarize
from kinex_eval.task_harness import RUNTIME_SCHEMA, handson
from kinex_eval.task_harness.benchmark_config import Benchmark
from kinex_eval.task_harness.catalog import catalog
from kinex_eval.task_harness.ros_security import device_permissions
from kinex_eval.task_harness.sim_runtime import launch_options, validate_episode

ROOT = Path(__file__).resolve().parents[1]
SIM = Path(os.environ.get("KINEX_SIM_PROJECT", ROOT.parent / "kinex-sim"))
FAMILY = family_loader.load(ROOT, "task06")


@pytest.mark.parametrize(("track", "size", "total", "digest"), [
    ("zero_shot", 66, 660, "013e409e6828afb4a909acdea44956a8ab689f3b8c2071ed91373291961f8072"),
    ("multi_task", 66, 5800, "1eacc3a3f900ecc7badda6a03052c27933506c2f19956cebc2110d0d1526054f"),
    ("single_task", 50, 5000, "7df594b57e173d06167e86615337652aba0a18527f593db8cccc66fa62150fda"),
])
def test_upstream_manifests_and_public_universe(track, size, total, digest):
    config = FAMILY.configuration(None if track == "zero_shot" else FAMILY.DIRECTORY / f"{track}.yaml")
    assert Benchmark.from_dict(config.as_dict()) == config
    plans = sorted([handson.plan(config.protocol, t["id"]) for t, _ in catalog(FAMILY.task_source(), config)],
                   key=lambda p: p["task"])
    assert len(plans) == size and sum(p["trials"] for p in plans) == total

    def sha(rows):
        lines = (json.dumps(row, sort_keys=True, separators=(",", ":")) for row in rows)
        return hashlib.sha256("\n".join(lines).encode()).hexdigest()

    # handson.evaluation.leaderboard.manifest_sha256 and PUBLIC_UNIVERSE_SHA256.
    assert sha(plans) == digest
    if track == "single_task":
        with pytest.raises(ValueError, match="Transfer"):
            catalog(FAMILY.task_source(), config, ["handson/eval-gen07-stack-boxes"])
    else:
        universe = (dict(task=p["task"], trial=i, seed=handson.public_seed(p["task"], i))
                    for p in plans for i in range(100))
        assert sha(universe) == "b374ad0c2d0bfae1d93f8ecf8034c948f3c5a97fa4edda3aa15c96a91f9e464d"
    raw = config.as_dict()
    raw["protocol"]["seeds"] = [0]
    with pytest.raises(ValueError, match="HandsOn"):
        Benchmark.from_dict(raw)


@pytest.fixture
def generated(tmp_path):
    entries = tasks(SIM, "handson")
    write_json(tmp_path / "tasks.json", list(entries.values()))
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "kinex-sim/deployment/1", "backend": "handson",
                            "benchmark_runtime": RUNTIME_SCHEMA, "image": "sha256:" + "a"*64})
    out = tmp_path / "generated"
    result = FAMILY.generate(FAMILY.configuration(), FAMILY.task_source(), tmp_path, deployment,
                             out, agent_image="sha256:" + "b"*64)
    assert len(entries) == len(result) == 66
    for entry in result:
        path = out / entry["path"]
        spec, = read_json(path / "tests/protocol.json")["episode_specs"]
        assert spec["max_steps"] == entries[entry["id"]]["max_steps"]
        assert spec["seed"] is None and spec["instruction_template"]["policy"] == "native"
        assert spec["hold_to_step_limit"]
    return out


def test_candidate_evidence_and_device_boundary(generated, tmp_path, monkeypatch):
    task = generated / "24-t24-place-ball-in-bowl"
    services = yaml.safe_load((task / "environment/docker-compose.yaml").read_text())["services"]
    assert "KINEX_EVAL_HANDSON" in str(services["sim"]) and "HANDSON" not in str(services["main"])
    config = read_json(task / "environment/sim/coordinator.json")
    monkeypatch.setattr(handson, "OWNER", tmp_path)
    native = "t24_place_ball_in_bowl"
    write_json(tmp_path / "request.json", {"task": native, "candidate": 1})
    handson.select_candidate(config)
    spec, = config["episodes"]
    assert spec["evaluation"]["seed"] == 409235798
    assert launch_options(spec)["seed"] == 1 and launch_options(spec)["early_stop"]
    episode = {"task_id": spec["task"]["id"], "execution_mode": "stepped", "period_s": 1/30,
               "early_stop": True, "max_steps": 321, "scene": {}, "initialization": {"native_seed": 409235798}}
    outcome = {"task": native, "seed": 1, "native_seed": 409235798, "step": 5, "time_s": 5/30,
               "success": False, "done": True, "reason": "failure", "reward": 0}
    record = {"valid": True, "session": "run", "seed": 1, "terminal": {"id": "run", "episodes": [outcome]},
              "description": {"task": native, "seed": 1, "episode": episode}}

    def verify():
        path = tmp_path / "journal"
        path.write_text(json.dumps(outcome) + "\n")
        return validate_episode(record, spec=spec, journal=path)

    assert verify()["evaluation"] == spec["evaluation"]
    outcome["native_seed"] = 1
    with pytest.raises(ValueError, match="native seed"):
        verify()
    episode["initialization"]["native_seed"] = 1
    with pytest.raises(ValueError, match="initialization"):
        verify()
    rig = SIM / "simulators/handson/rigs/handson-rokae-wuji/devices"
    profiles = [yaml.safe_load(p.read_text()) for p in rig.glob("*/profile.yaml")]
    for profile in profiles:
        handson.policy_profile(profile)
        if profile["type"] == "rgb":
            assert profile["frames"]["base"]["translation_m"] == "???"
            assert set(profile["operations"]) == {"image"}
    publish, subscribe = device_permissions(profiles)
    for side in ("left", "right"):
        assert f"rt/{side}_arm/joint_state" not in subscribe
        assert {f"rt/{side}_arm/pose_state", f"rt/{side}_hand/joint_state"} <= subscribe
        assert {f"rt/{side}_arm/pose_target", f"rt/{side}_hand/joint_target"} <= publish
    assert {f"rt/{name}_camera/image" for name in ("head", "left", "right")} <= subscribe


@pytest.mark.parametrize("configuration", [None, "default", "basic", "v14", "restricted"])
def test_owner_workspace_and_permissions(generated, tmp_path, monkeypatch, configuration):
    from kinex_sim.catalog import robots

    from kinex_eval.task_harness import ros_security
    from kinex_eval.task_harness.coordinator import Coordinator

    config = read_json(generated / "24-t24-place-ball-in-bowl/environment/sim/coordinator.json")
    config["runtime_root"] = str(SIM.resolve())
    options = {"config": configuration} if configuration else {}
    spec = handson.candidate_spec(config["episodes"][0], 1)
    config["episodes"] = [spec]
    owner = Coordinator(config, tmp_path / "state", options=options)
    monkeypatch.setattr(robots, "changes", lambda *args: {})  # skip the upstream camera hook

    def check_permissions(private, public, profiles):
        publish, subscribe = device_permissions(profiles)
        for topic in ("rt/right_arm/joint_state", "rt/head_camera/camera_info"):
            assert (topic in subscribe) == (configuration != "restricted")
        assert {"rt/right_arm/pose_target", "rt/right_hand/joint_target"} <= publish
        assert "rt/right_arm/joint_target" not in publish
        raise StopIteration

    monkeypatch.setattr(ros_security, "create", check_permissions)
    with pytest.raises(StopIteration):
        owner.start_next()
    root = owner.public / "episode_01/.kinex"
    for path in ("lib/bimanual.py", "skills/playbook/SKILL.md"):
        assert (root / path).is_file() == (configuration == "v14")
    assert launch_options(spec)["configuration"] == ("v14" if configuration == "v14" else "basic")


@pytest.mark.parametrize("configuration", [None, "default", "basic", "v14", "restricted"])
def test_ordered_launch_recovery_resume_and_report(generated, monkeypatch, tmp_path, configuration):
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    args = dict(model="openai/test", gpu="0", jobs=tmp_path / "jobs", name="suite")
    task = generated / "24-t24-place-ball-in-bowl"
    for options in ({"seed": [9]}, {"config": ["v14"], "seed": [9]}, {"config": ["unknown"]}):
        with pytest.raises(ValueError, match="overrides"):
            runner.run(task, sim=options, dry_run=True, **args)
    if configuration:
        args["sim"] = {"config": [configuration]}
    plan = runner.run(generated, dry_run=True, **args)
    selected = "basic" if configuration in (None, "default") else configuration
    assert plan["planned"] == 660 and plan["sim_configuration"] == selected
    assert plan["experimental"] is (selected != "restricted")
    calls = []

    def launch(config, variables, unsets, extra):
        assert json.loads(variables["KINEX_EVAL_SIM"]) == {"config": selected}
        owner = Path(variables["KINEX_EVAL_HANDSON"])
        monkeypatch.setattr(handson, "OWNER", owner)
        settings = read_json(task / "environment/sim/coordinator.json")
        handson.select_candidate(settings)
        spec, = settings["episodes"]
        candidate = spec["seed"]
        calls.append(candidate)
        assert config["agents"][0]["kwargs"]["max_model_calls_per_trial"] == 100
        if candidate == 1:
            handson.record_launch_error(spec, RuntimeError(
                "WorkerError: native ResetRejected: upstream rejects the reset of t24_place_ball_in_bowl seed 1 (drift)"))
        elif candidate == 2 and calls.count(2) == 1 or candidate == 5:
            handson.record_launch_error(spec, RuntimeError("other error mentioning ResetRejected"))
        else:
            result = Path(config["jobs_dir"]) / config["job_name"] / "trial"
            write_json(result / "result.json", {"task_name": "t24", "trial_name": "test", "step_results": [
                {"step_name": "episode_01", "agent_execution": {"finished_at": "now"}}]})
            write_json(result / "steps/episode_01/verifier/episode.json", {
                "episode": 1, "planned_episodes": 1, "evaluation": spec["evaluation"], "valid": True,
                "success": candidate != 0, "steps": 1, "reason": "failure" if not candidate else "success"})

        return {"returncode": 0}

    monkeypatch.setattr(runner, "_launch", launch)
    result = runner.run(task, **args)
    assert calls == [0, 1, 2, 2, 3, 4, 5, 5, 5, 6, 7, 8, 9, 10]
    assert result["scored"] == 9 and result["reset_rejected"] == result["missing"] == 1
    assert result["results"][2]["trial"] == 1 and result["results"][2]["attempts"] == 2
    assert result["overall"]["rate"] == .8 and not result["full_track"]
    calls.clear()
    assert runner.run(task, **args) == result and not calls
    assert summarize(args["jobs"])["handson"][0]["overall"] == result["overall"]
    label = f"{selected} (experimental)" if selected != "restricted" else "restricted"
    assert f"| {label} |" in (args["jobs"] / "report.md").read_text()
    if selected == "basic":
        assert runner.run(task, **{**args, "sim": {"config": ["basic"]}}) == result and not calls
    with pytest.raises(ValueError, match="changed"):
        runner.run(task, **{**args, "sim": None if selected != "basic" else {"config": ["restricted"]}})
    with pytest.raises(ValueError, match="changed"):
        runner.run(task, **{**args, "model": "openai/different"})


def test_candidate_exhaustion_and_task_macro(tmp_path):
    plan = handson.plan(FAMILY.configuration().protocol, "handson/t03-cover-box")

    def reject(plan, candidate, directory):
        evaluation = {**plan, "candidate": candidate, "seed": handson.public_seed(plan["task"], candidate)}
        write_json(directory / "owner/launch-error.json",
                   {"evaluation": evaluation, "reset_rejected": True, "error": "reset failure"})

    rows = handson_run.collect_task(tmp_path, plan, reject)
    assert [r["candidate"] for r in rows] == [*range(20), *([None]*10)]
    assert all(row["status"] == "missing" for row in rows[-10:])
    values = [{"planned": 100, "successes": 100}] * 50 + [{"planned": 50, "successes": 0}] * 16
    assert handson_run.macro(values)["percent"] == 75.76
