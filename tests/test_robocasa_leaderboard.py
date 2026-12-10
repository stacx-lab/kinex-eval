"""The RoboCasa365 leaderboard family: upstream's multi-task evaluation on kinex-sim's basic and v10 rigs."""

import json
import math
import os
import sys
import tomllib
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from kinex_eval.family_loader import load
from kinex_eval.io import read_json, write_json
from kinex_eval.report import summarize
from kinex_eval.robocasa_report import SPLITS
from kinex_eval.task_harness import RUNTIME_SCHEMA, sim_options, sim_runtime
from kinex_eval.task_harness.catalog import catalog
from kinex_eval.task_harness.generation import FINAL_RESPONSE
from kinex_eval.task_harness.sim_runtime import launch_options, validate_episode

ROOT = Path(__file__).resolve().parents[1]
ROS = Path(os.environ.get("KINEX_SIM_PROJECT", ROOT / "third_party/kinex-sim"))
NAME = "robocasa-leaderboard"


def test_family_is_upstreams_multitask_evaluation_of_task01s_tasks():
    family, task01 = load(ROOT, NAME), load(ROOT, "task01")
    config = family.configuration()
    assert config.protocol.version == "independent-evaluation-v1"
    assert config.protocol.episodes == 50 and config.protocol.seeds == tuple(range(1000, 1050))
    # Disjoint from the seeds earlier RoboCasa runs used: development (pretrain 0-4) and task01's.
    assert not set(config.protocol.seeds) & {*range(5), *task01.configuration().protocol.seeds}
    assert config.protocol.instruction_source == "native" and config.protocol.memory_retention == "reset"
    assert not config.protocol.previous_episode_feedback
    # kinex-sim's default rig, basic; v10 is a run's --sim-config.
    assert config.environment == {"stop_on_success": True, "hold_to_step_limit": True, "recording": True,
                                  "scene": {"split": "pretrain"}}
    tasks = [task for task, _ in catalog(family.task_source(), config)]
    assert tasks == [task for task, _ in catalog(task01.task_source(), task01.configuration())]
    assert [task["id"] for task in tasks] == [f"robocasa/{name}" for names in SPLITS.values() for name in names]
    assert [len(names) for names in SPLITS.values()] == [18, 16, 16]


def test_companion_pins_the_leaderboards_robocasa():
    if not (ROS / "pixi.lock").exists():
        pytest.skip("requires the kinex-sim companion")
    manifest = tomllib.loads((ROS / "simulators/robocasa/simulator.toml").read_text())
    assert manifest["source_revision"] == load(ROOT, NAME).REVISION
    limits = {entry["id"]: entry["max_steps"]
              for entry in tomllib.loads((ROS / "simulators/robocasa/tasks.toml").read_text())["tasks"]}
    assert all(f"robocasa/{name}" in limits for names in SPLITS.values() for name in names)


def prepare(tmp_path, family, benchmark, revision=None):
    write_json(tmp_path / "tasks.json", [
        {"id": task["id"], "robot": task["robot"], "native_task": task["id"].split("/", 1)[1], "max_steps": 600}
        for task, _ in catalog(family.task_source(), benchmark)])
    manifest = {"source_revision": revision or load(ROOT, NAME).REVISION, "configurations": {"basic": {}, "v10": {}}}
    path = tmp_path / "deployment.json"
    write_json(path, {"schema": "kinex-sim/deployment/1", "backend": "robocasa", "image": "sha256:" + "1" * 64,
                      "benchmark_runtime": RUNTIME_SCHEMA, "source_identities": {"manifest": manifest}})
    return path


@pytest.mark.parametrize("configuration", [None, "v10"])
def test_basic_and_v10_episodes_hold_to_the_step_limit_in_pretraining_kitchens(tmp_path, configuration):
    family = load(ROOT, NAME)
    benchmark = family.configuration()
    if configuration:
        value = benchmark.as_dict()
        value["environment"]["configuration"] = configuration
        benchmark = benchmark.from_dict(value, "robocasa")
    identifiers = ["robocasa/close-blender-lid", "robocasa/weigh-ingredients"]
    deployment = prepare(tmp_path, family, benchmark)
    out = tmp_path / "tasks"
    generated = family.generate(benchmark, family.task_source(), tmp_path, deployment, out,
                                agent_image="sha256:" + "2" * 64, identifiers=identifiers)
    assert len(generated) == len(identifiers) * 50
    for entry in generated:
        directory = out / entry["path"]
        spec, = read_json(directory / "tests/protocol.json")["episode_specs"]
        assert spec["hold_to_step_limit"] is True and spec["scene"] == {"split": "pretrain"}
        assert spec.get("configuration") == configuration and 1000 <= spec["seed"] < 1050
        options = launch_options(spec)
        assert options["early_stop"] is True and options["scene"] == {"split": "pretrain"}
        assert options.get("configuration") == configuration
        toml = tomllib.loads((directory / "task.toml").read_text())
        assert toml["verifier"]["timeout_sec"] == 3600
        assert all(step["verifier"]["timeout_sec"] == 3600 for step in toml["steps"])
        prompt = (directory / "steps/episode_01/instruction.md").read_text()
        assert FINAL_RESPONSE[True] in prompt and FINAL_RESPONSE[False] not in prompt and "${" not in prompt
        # A run's --sim-config v10 over basic's tasks launches v10 with the same protocol.
        ran = sim_options.apply(spec, {"config": "v10"})
        assert {key: ran[key] for key in ("hold_to_step_limit", "scene", "seed", "max_steps")} == {
            key: spec[key] for key in ("hold_to_step_limit", "scene", "seed", "max_steps")}
        assert launch_options(ran)["configuration"] == "v10"


def test_generation_requires_the_leaderboards_robocasa(tmp_path):
    family = load(ROOT, NAME)
    benchmark = family.configuration()
    deployment = prepare(tmp_path, family, benchmark, revision="456174f62b89b8fca99eaaf33949c29fec9cfc2a")
    with pytest.raises(ValueError, match="not the leaderboard's"):
        family.generate(benchmark, family.task_source(), tmp_path, deployment, tmp_path / "tasks",
                        agent_image="sha256:" + "2" * 64)


def test_task01_keeps_its_final_response_prompt(tmp_path):
    family = load(ROOT, "task01")
    benchmark = family.configuration()
    assert "hold_to_step_limit" not in benchmark.environment
    deployment = prepare(tmp_path, family, benchmark)
    generated = family.generate(benchmark, family.task_source(), tmp_path, deployment, tmp_path / "tasks",
                                agent_image="sha256:" + "2" * 64, identifiers=["robocasa/close-fridge"])
    directory = tmp_path / "tasks" / generated[0]["path"]
    assert FINAL_RESPONSE[False] in (directory / "steps/episode_01/instruction.md").read_text()
    assert "hold_to_step_limit" not in read_json(directory / "tests/protocol.json")["episode_specs"][0]
    assert tomllib.loads((directory / "task.toml").read_text())["verifier"]["timeout_sec"] == 1800


def episode(tmp_path, hold, reason, steps):
    spec = {"task": {"id": "robocasa/close-fridge"}, "native_task": "close-fridge", "seed": 1000, "max_steps": 600,
            "scene": {"split": "pretrain"}, "provider": "kinex-sim",
            "instruction_template": {"policy": "native", "bindings": {}, "prompt": ""},
            **({"hold_to_step_limit": True} if hold else {})}
    kitchen = {"split": "pretrain", "layout_id": 12, "style_id": 12}
    outcome = {"task": "close-fridge", "seed": 1000, "step": steps, "time_s": steps * .05, "success": False,
               "reward": 0., "done": reason != "stopped", "reason": reason, **kitchen}
    described = {"task": "close-fridge", "seed": 1000, "instruction": "", "episode": {
        "execution_mode": "stepped", "period_s": .05, "max_steps": 600, "early_stop": True, "configuration": None,
        "scene": spec["scene"], "initialization": kitchen, "recording": None, "run": "native",
        "task_id": "robocasa/close-fridge"}}
    record = {"valid": True, "seed": 1000, "session": "native", "description": described,
              "terminal": {"id": "native", "episodes": [outcome]}}
    journal = tmp_path / "episode-results.jsonl"
    journal.write_text(json.dumps(outcome) + "\n")
    return validate_episode(record, spec=spec, journal=journal)


def test_a_held_episode_ends_at_its_step_limit_not_when_its_agent_stops(tmp_path):
    assert episode(tmp_path, True, "timeout", 600)["reason"] == "step_limit"
    assert episode(tmp_path, False, "stopped", 120)["reason"] == "stopped"
    with pytest.raises(ValueError, match="stopped a held episode"):
        episode(tmp_path, True, "stopped", 120)


def test_owner_holds_an_unended_episode_as_its_own_enclave(tmp_path, monkeypatch):
    api = pytest.importorskip("kinex_sim.runs.api")
    journal = tmp_path / "episode-results.jsonl"
    security = {"ROS_SECURITY_ENCLAVE_OVERRIDE": "/owner", "ROS_SECURITY_KEYSTORE": str(tmp_path / "keys")}
    for key in security:
        monkeypatch.delenv(key, raising=False)
    calls = []

    def execute(run, command, *, project=None):
        calls.append((run, command[:2], command[3:], {key: os.environ.get(key) for key in security}))
        journal.write_text('{"reason": "timeout"}\n')
        return 0
    monkeypatch.setattr(api, "execute", execute)
    running = SimpleNamespace(record={"id": "run"}, project=tmp_path, security=security)
    sim_runtime.hold_to_step_limit(running, journal)
    assert calls == [("run", ["python", "-c"], [str(journal)], security)]
    assert not set(security) & set(os.environ)
    sim_runtime.hold_to_step_limit(running, journal)  # an episode that has ended needs no hold
    assert len(calls) == 1
    journal.unlink()
    monkeypatch.setattr(api, "execute", lambda *args, **kwargs: 0)
    with pytest.raises(RuntimeError, match="did not run the episode to its end"):
        sim_runtime.hold_to_step_limit(running, journal)


def test_a_failed_hold_still_stops_the_simulator_and_invalidates_the_episode(tmp_path, monkeypatch):
    pytest.importorskip("kinex_sim.runs.api")
    closed = []

    def fail(running, journal):
        raise RuntimeError("the world did not end")
    monkeypatch.setattr(sim_runtime, "hold_to_step_limit", fail)
    (tmp_path / "run").mkdir()
    running = SimpleNamespace(record={"id": "run", "run_file": str(tmp_path / "run/run.json"), "state": "stopped",
                                      "exit_code": 0}, project=tmp_path, close=lambda: closed.append(True))
    coordinator = SimpleNamespace(running=running, private=tmp_path / "private", descriptions=[{}], records=[],
                                  config={"episodes": [{"seed": 1000, "hold_to_step_limit": True}]})
    sim_runtime.finish(coordinator, 1)
    report = read_json(tmp_path / "private/episode_01/result.json")
    assert closed == [True] and report["valid"] is False and "the world did not end" in report["error"]


class World:
    """A stepped world's services as the hold script sees them: a wait advances at most chunk seconds, as a goal's
    end cuts it short, and the world records its episode at max_s."""

    def __init__(self, journal, max_s, chunk):
        self.journal, self.max_s, self.chunk = journal, max_s, chunk
        self.time_s, self.calls = 0., []

    def call(self, name, request):
        self.calls.append(name)
        if name == "now":
            return SimpleNamespace(time_s=self.time_s, used_s=self.time_s, max_s=self.max_s)
        if name == "wait":
            self.time_s = min(self.time_s + min(request, self.chunk), self.max_s)
            if self.time_s == self.max_s:
                self.journal.write_text('{"reason": "timeout"}\n')
        return SimpleNamespace(time_s=self.time_s, message="ok")


def hold(monkeypatch, world):
    class Client:
        def __init__(self, kind, name):
            self.name = name.removeprefix("/world/")

        def wait_for_service(self, timeout_sec):
            return True

        def call_async(self, request):
            return SimpleNamespace(done=lambda: True, result=lambda value=world.call(self.name, request): value)

    def module(name, **attributes):
        value = ModuleType(name)
        value.__dict__.update(attributes)
        monkeypatch.setitem(sys.modules, name, value)

    node = SimpleNamespace(create_client=Client, destroy_node=lambda: None)
    module("rclpy", init=lambda: None, create_node=lambda name: node, shutdown=lambda: None,
           spin_until_future_complete=lambda node, future, timeout_sec: None)
    module("custom_interfaces")
    module("custom_interfaces.srv", Now=SimpleNamespace(Request=lambda: None),
           Wait=SimpleNamespace(Request=lambda seconds: seconds))
    module("std_srvs")
    module("std_srvs.srv", Trigger=SimpleNamespace(Request=lambda: None))
    namespace = {"__name__": "hold"}
    path = ROOT / "src/kinex_eval/task_harness/hold_to_step_limit.py"
    exec(compile(path.read_text(), str(path), "exec"), namespace)
    namespace["main"](str(world.journal))


def test_hold_script_cancels_the_agents_wait_and_waits_out_the_budget(tmp_path, monkeypatch):
    world = World(tmp_path / "episode-results.jsonl", 10., 4.)
    hold(monkeypatch, world)
    assert world.calls == ["stop", "now", "wait", "now", "wait", "now", "wait"] and world.time_s == 10.


@pytest.mark.parametrize(("max_s", "chunk", "message"), [(10., 0., "does not advance"),
                                                         (math.inf, 4., "no time left")])
def test_hold_script_fails_a_world_that_cannot_end(tmp_path, monkeypatch, max_s, chunk, message):
    with pytest.raises(SystemExit, match=message):
        hold(monkeypatch, World(tmp_path / "episode-results.jsonl", max_s, chunk))


def trial(root, task, seed, success, *, valid=True, split="pretrain", agent="kinex"):
    name = f"{split}-{task.split('/')[1]}-{seed}"
    write_json(root / name / "result.json", {
        "trial_name": name, "task_name": f"{task}-seed-{seed}", "agent_info": {"name": agent},
        "step_results": [{"step_name": "episode_01", "agent_result": {}}]})
    verifier = root / name / "steps/episode_01/verifier"
    write_json(verifier / "protocol.json", {"version": "independent-evaluation-v1", "episode_specs": [
        {"task": {"id": task}, "seed": seed, "scene": {"split": split}}]})
    write_json(verifier / "episode.json", {
        "episode": 1, "planned_episodes": 1, "valid": valid, "success": success if valid else None,
        **({"scene": {"split": split, "layout_id": 12, "style_id": 12}} if valid else {})})
    return root / name


def test_leaderboard_scores_weight_splits_by_their_tasks(tmp_path):
    # Atomic-Seen succeeds in both seeds, Composite-Seen in one, Composite-Unseen in none.
    rates = {"atomic_seen": (True, True), "composite_seen": (True, False), "composite_unseen": (False, False)}
    for split, names in SPLITS.items():
        for name in names:
            for seed, success in zip((1000, 1001), rates[split]):
                trial(tmp_path, f"robocasa/{name}", seed, success)
    trial(tmp_path, "robocasa/close-fridge", 20, True, split="target")
    report = summarize(tmp_path, tmp_path / "report")
    pretrain, target = sorted(report["robocasa365"], key=lambda entry: entry["kitchens"])
    assert pretrain["kitchens"] == "pretrain" and pretrain["complete"] and pretrain["episodes_per_task"] == [2]
    assert pretrain["overall"] == 52.0  # (18 * 100 + 16 * 50 + 16 * 0) / 50
    assert pretrain["leaderboard"] == {"atomic_seen_success": 100.0, "composite_seen_success": 50.0,
                                       "composite_unseen_success": 0.0}
    assert target["kitchens"] == "target" and "leaderboard" not in target and target["overall"] is None
    assert "## RoboCasa365 leaderboard" in (tmp_path / "report/report.md").read_text()
    invalid = trial(tmp_path, "robocasa/close-fridge", 1001, None, valid=False)
    pretrain = next(entry for entry in summarize(tmp_path)["robocasa365"] if entry["kitchens"] == "pretrain")
    assert not pretrain["complete"] and "leaderboard" not in pretrain
    assert pretrain["splits"]["atomic_seen"]["success"] == 100.0  # its valid episode still counts
    invalid.rename(tmp_path / "duplicate")
    trial(tmp_path, "robocasa/close-fridge", 1001, True)
    pretrain = next(entry for entry in summarize(tmp_path)["robocasa365"] if entry["kitchens"] == "pretrain")
    assert pretrain["duplicate_task_seeds"] and pretrain["overall"] is None
