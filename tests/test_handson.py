"""HandsOn protocol fixtures use Kinex-Sim's catalog and require no simulator installation."""

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest
import yaml
from kinex_sim.catalog import tasks

from kinex_eval import cli, family_loader, handson_run, runner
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
    # handson-eval-v1 has no model-call budget; a run may set one and must then give a positive integer.
    assert "max_model_calls_per_trial" not in config.protocol.evaluation
    raw = config.as_dict()
    raw["protocol"]["evaluation"]["max_model_calls_per_trial"] = 100
    assert Benchmark.from_dict(raw).protocol.evaluation["max_model_calls_per_trial"] == 100
    for invalid in (0, 2.5, True):
        raw["protocol"]["evaluation"]["max_model_calls_per_trial"] = invalid
        with pytest.raises(ValueError, match="model-call limit"):
            Benchmark.from_dict(raw)


@pytest.fixture
def generated(tmp_path, request):
    entries = tasks(SIM, "handson")
    write_json(tmp_path / "tasks.json", list(entries.values()))
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "kinex-sim/deployment/1", "backend": "handson",
                            "benchmark_runtime": RUNTIME_SCHEMA, "image": "sha256:" + "a"*64})
    out = tmp_path / "generated"
    config = FAMILY.configuration().as_dict()
    param = getattr(request, "param", None)
    if isinstance(param, dict):
        config["protocol"]["evaluation"].update(param)
    elif param:
        config["environment"]["configuration"] = param
    result = FAMILY.generate(Benchmark.from_dict(config), FAMILY.task_source(), tmp_path, deployment,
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


@pytest.mark.parametrize(("requested", "resolved"), [
    (None, None), ("future-alias", "new-devices"), ("another-alias", None),
])
def test_owner_uses_simulator_configuration_and_export(generated, tmp_path, monkeypatch, requested, resolved):
    from kinex_sim.catalog import robots
    from kinex_sim.runs import api

    from kinex_eval.task_harness import coordinator, ros_security

    path = generated / "24-t24-place-ball-in-bowl/environment/sim/coordinator.json"
    config = read_json(path)
    write_json(path, {**config, "runtime_root": str(SIM.resolve())})
    monkeypatch.setattr(handson, "OWNER", tmp_path)
    write_json(tmp_path / "request.json", {"task": "t24_place_ball_in_bowl", "candidate": 1})
    state = tmp_path / "state"
    monkeypatch.setattr(sys, "argv", ["coordinator", str(path), "--root", str(state)])
    options = {"config": requested} if requested else {}
    monkeypatch.setenv("KINEX_EVAL_SIM", json.dumps(options))
    operation = {"endpoint": "/new_sensor/sample", "transport": "topic", "direction": "output"}

    def setup(selection, directory, **kwargs):
        assert kwargs["configuration"] == requested and kwargs["seed"] == 1
        device = directory / ".kinex/devices/new_sensor"
        device.mkdir(parents=True)
        (device / "profile.yaml").write_text(yaml.safe_dump({
            "name": "new_sensor", "operations": {"sample": operation, "reset": {}}}))
        return {"configuration": resolved}

    def check_permissions(private, public, profiles):
        assert profiles == [{"name": "new_sensor", "operations": {"sample": operation}}]
        assert "rt/new_sensor/sample" in device_permissions(profiles)[1]
        return {}

    def launch(selection, *, project, options):
        assert options.get("configuration") == resolved
        assert options["seed"] == 1 and options["execution_mode"] == "stepped"
        raise StopIteration

    monkeypatch.setattr(robots, "setup", setup)
    monkeypatch.setattr(ros_security, "create", check_permissions)
    monkeypatch.setattr(api, "launch", launch)
    with pytest.raises(StopIteration):
        coordinator.main()
    evidence = read_json(state / "private/sim.json")
    assert evidence["options"] == options and evidence["episodes"][0]["configuration"] == resolved


@pytest.mark.parametrize("generated", [{"max_model_calls_per_trial": 100}], indirect=True)
def test_explicit_model_call_budget_reaches_kinex(generated, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    args = dict(model="openai/test", gpu="0", jobs=tmp_path / "jobs", name="suite", dry_run=True)
    assert runner.run(generated, **args)["max_model_calls_per_trial"] == 100
    del args["dry_run"]
    config, _, _ = runner.job_config(generated, **args)
    assert config["agents"][0]["kwargs"]["max_model_calls_per_trial"] == 100


@pytest.mark.parametrize("generated", ["future-workspace"], indirect=True)
def test_manifest_configuration_and_run_override(generated, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    args = dict(model="openai/test", gpu="0", jobs=tmp_path / "jobs", name="suite", dry_run=True)
    assert runner.run(generated, **args)["sim_configuration"] == "future-workspace"
    _, sim = cli.sim_arguments(["run", "task06", "--sim-config", "2027", "true", "null"])
    plans = runner.run(generated, sim=sim, **args)["runs"]
    assert [plan["sim_configuration"] for plan in plans] == ["2027", "true", "null"]
    with pytest.raises(ValueError, match="requires a configuration name"):
        cli.sim_arguments(["run", "task06", "--sim-config"])


@pytest.mark.parametrize("configuration", [None, "future-workspace"])
def test_ordered_launch_recovery_resume_and_report(generated, monkeypatch, tmp_path, configuration):
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    args = dict(model="openai/test", gpu="0", jobs=tmp_path / "jobs", name="suite")
    task = generated / "24-t24-place-ball-in-bowl"
    for options in ({"seed": [9]}, {"config": ["future-workspace"], "seed": [9]}, {"execution_mode": ["realtime"]}):
        with pytest.raises(ValueError, match="overrides"):
            runner.run(task, sim=options, dry_run=True, **args)
    if configuration:
        args["sim"] = {"config": [configuration]}
    plan = runner.run(generated, dry_run=True, **args)
    assert plan["planned"] == 660 and plan["sim_configuration"] == configuration
    assert plan["experimental"] is True
    calls = []

    def launch(config, variables, unsets, extra):
        assert json.loads(variables.get("KINEX_EVAL_SIM", "{}")) == ({"config": configuration} if configuration else {})
        owner = Path(variables["KINEX_EVAL_HANDSON"])
        monkeypatch.setattr(handson, "OWNER", owner)
        settings = read_json(task / "environment/sim/coordinator.json")
        handson.select_candidate(settings)
        spec, = settings["episodes"]
        candidate = spec["seed"]
        calls.append(candidate)
        assert config["agents"][0]["kwargs"]["max_model_calls_per_trial"] is None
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
    label = f"{configuration or 'simulator default'} (experimental)"
    assert f"| {label} |" in (args["jobs"] / "report.md").read_text()
    with pytest.raises(ValueError, match="changed"):
        runner.run(task, **{**args, "sim": {"config": ["another-workspace"]}})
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
