"""kinex-sim provider contracts without GPU simulators or paid model requests."""

import copy
import hashlib
import json
import os
import shutil
import subprocess
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from string import Template

import pytest
import yaml

from kinex_eval import family_loader
from kinex_eval.agent_adapters.kinex.instructions import adapt_instruction
from kinex_eval.io import write_json
from kinex_eval.task_harness import RUNTIME_SCHEMA
from kinex_eval.task_harness.backends import BACKENDS
from kinex_eval.task_harness.catalog import catalog
from kinex_eval.task_harness.generation import FINAL_RESPONSE, generate
from kinex_eval.task_harness.ros_security import create, device_permissions
from kinex_eval.task_harness.sim_runtime import launch_options, validate_catalog, validate_episode

ROOT = Path(__file__).resolve().parents[1]
ROS = Path(os.environ.get("KINEX_SIM_PROJECT", ROOT.parent / "kinex-sim"))
TWIN_HARD = ROOT / "tasks/task03/hard.yaml"
# task04's RoboDojo protocol runs upstream's saved layouts; its own tests below cover it.
FAMILIES = {"task01": 50, "task02": 40, "task03": 50, "task05": 10, "task07": 50, "task08": 400}
PERIODS = {"robocasa": .05, "libero": .05, "robotwin": .04, "robotwin-plus": .04, "robodojo": .04, "behavior": 1 / 30}


def test_robodojo_generates_upstreams_evaluation_set_with_native_budgets(tmp_path, monkeypatch):
    from collections import Counter

    from kinex_sim.catalog import simulator, tasks

    from kinex_eval.task_harness.benchmark_config import Benchmark
    from kinex_eval.task_harness.instructions import resolve_instruction
    from kinex_eval.task_harness.robodojo import DIMENSIONS, NATIVE_ORDER, episode_plan

    family = family_loader.load(ROOT, "task04")
    config = family.configuration()
    assert Benchmark.from_dict(config.as_dict()) == config
    assert config.protocol.seeds == (0,) and config.protocol.episodes == 50
    assert config.protocol.memory_retention == "reset" and not config.protocol.previous_episode_feedback
    assert "configuration" not in config.environment
    entries = list(tasks(ROS, "robodojo").values())
    for entry in entries:
        entry["saved_layouts"] = [{"layout_id": i, "layout_file": f"{entry['native_task']}_{i}.json",
            "layout_sha256": hashlib.sha256(f"{entry['native_task']}:{i}".encode()).hexdigest()}
            for i in range(55)]
    write_json(tmp_path / "tasks.json", entries)
    revision = simulator("robodojo", ROS)[2]["source_revision"]
    deployment = {"schema": "kinex-sim/deployment/1", "backend": "robodojo",
               "image": "sha256:" + "1" * 64,
               "benchmark_runtime": RUNTIME_SCHEMA, "source_identities": {"manifest": {"source_revision": revision}}}
    write_json(tmp_path / "deployment.json", {**deployment, "benchmark_runtime": "kinex-eval/task-harness/10"})
    output = tmp_path / "generated"
    with pytest.raises(ValueError, match="predate"):
        generate(config, family.task_source(), tmp_path, tmp_path / "deployment.json", output,
                 agent_image="sha256:" + "2" * 64)
    write_json(tmp_path / "deployment.json", deployment)
    generated = generate(config, family.task_source(), tmp_path, tmp_path / "deployment.json", output,
                         agent_image="sha256:" + "2" * 64)
    assert len(generated) == 2100
    frozen = json.loads((output / "layout-manifest.json").read_text())
    assert frozen["schema"] == "kinex-eval/native-layouts/1" and len(frozen["episodes"]) == 2100
    plans, dimensions = [], Counter()
    prompt = Template((ROOT / "src/kinex_eval/task_harness/templates/episode-instruction.md").read_text())
    for task in generated:
        directory = output / task["path"]
        protocol = json.loads((directory / "tests/protocol.json").read_text())
        plan = protocol["episode_specs"]
        assert len(plan) == protocol["episodes"] == 1 and protocol["safety_timeout_sec"] == 10800
        assert protocol["version"] == "robodojo-v1" and protocol["instruction_policy"] == "native_detailed"
        toml = tomllib.loads((directory / "task.toml").read_text())
        assert len(toml["steps"]) == 1 and toml["agent"]["timeout_sec"] == 10860
        dimension = plan[0]["evaluation"]["dimension"]
        dimensions[dimension] += 1
        spec = plan[0]
        native = "Pick the green object."
        detail = "## Description\nPick the object.\n\n## Scoring\nThe object is above the table."
        description = {"id": spec["task"]["id"], "native_instruction": native, "detailed_instruction": detail}
        resolved = resolve_instruction(spec, {"task": description})
        assert resolved["policy"] == "native_detailed"
        assert resolved["instruction"] == native + "\n\n" + detail
        # The public export names its prompt template by digest, so the catalog goal stays private.
        assert spec["task"]["instruction"] not in json.dumps({**resolved, "instruction": None, "prompt": None})
        options = launch_options(spec)
        assert "configuration" not in spec and "configuration" not in options
        expected = prompt.substitute(goal=resolved["instruction"], final_response=FINAL_RESPONSE[False])
        assert adapt_instruction(resolved["prompt"]) == resolved["prompt"] == expected
        assert "await world.now()" in expected and "world.budget" not in expected
        assert "harness.md" not in expected and "command both arms" not in expected
        assert "move goal" not in expected and "grasp goal" not in expected
        assert options["early_stop"]
        compose = yaml.safe_load((directory / "environment/docker-compose.yaml").read_text())
        assert any("workspace-ownership.json" in v for v in compose["services"]["main"]["volumes"])
        plans.extend(plan)
    assert dimensions == {key: count * 50 for key, count in DIMENSIONS.items()} and len(plans) == 2100
    for key, invalid in (("native_instruction", None), ("detailed_instruction", ""),
                         ("detailed_instruction", "Lift <target>.")):
        with pytest.raises(ValueError, match="nonempty|unresolved"):
            resolve_instruction(spec, {"task": {**description, key: invalid}})
    from collections import defaultdict
    by_task = defaultdict(list)
    for spec in plans:
        by_task[spec["task"]["id"]].append(spec)
    natives = {e["id"]: e for e in reversed(entries)}
    # Upstream's evaluation set: each variant's first layouts in native order, whatever the catalog order.
    for plan in by_task.values():
        evaluation = [p["evaluation"] for p in plan]
        assert [e["layout_slot"] for e in evaluation] == list(range(50))
        assert {e["layout_sampling"] for e in evaluation} == {NATIVE_ORDER}
        assert all(p["seed"] == e["layout_id"] for p, e in zip(plan, evaluation))
        assert [p["evaluation"] for p in episode_plan(config, plan[0]["task"], natives)] == evaluation
        if evaluation[0]["dimension"] == "generalization":
            assert [(e["variant"], p["seed"]) for e, p in zip(evaluation, plan)] == [
                (variant, i) for variant in ("standard", "random") for i in range(25)]
            assert plan[25]["native_task"] == plan[0]["native_task"] + "_random"
        else:
            assert [p["seed"] for p in plan] == list(range(50))
    task = plans[0]["task"]
    short = copy.deepcopy(natives)
    short[task["id"]]["saved_layouts"] = short[task["id"]]["saved_layouts"][:24]
    with pytest.raises(ValueError, match="saved-layout inventory"):
        episode_plan(config, task, short)
    with pytest.raises(ValueError, match="upstream's 50 layouts at seed 0"):
        Benchmark.from_dict({**config.as_dict(), "protocol": {**config.as_dict()["protocol"], "seeds": [1]}})
    assert sum(p["evaluation"]["variant"] == "random" for p in plans) == 12 * 25
    limits = {p["native_task"]: p["max_steps"] for p in plans}
    assert limits["press_by_number"] == 700 and limits["fasten_screws"] == 1900
    assert (min(limits.values()), max(limits.values())) == (200, 1900)
    from kinex_eval.runner import job_config

    monkeypatch.setenv("OPENAI_API_KEY", "offline-test-key")
    kwargs = {"model": "openai/test", "endpoint": "openai/api",
              "gpu": "0", "jobs": tmp_path / "jobs", "name": "offline"}
    with pytest.raises(ValueError, match="pricing.model"):
        job_config(output, **kwargs)
    pricing = {"model": "openai/test", "service_tier": "default", "as_of": "2026-11-18",
               "source": "https://example.org/fixture-only", "tiers": [{"above_input_tokens": 0,
                    "input": 10, "cache_read": 1, "cache_write": 12, "output": 50}]}
    write_json(tmp_path / "agent.json", {"pricing": pricing})
    job, _, _ = job_config(output, agent_config=tmp_path / "agent.json", **kwargs)
    assert len(job["tasks"]) == 2100 and job["n_attempts"] == 1 and job["retry"]["max_retries"] == 0
    assert job["agents"][0]["kwargs"]["pricing"] == pricing
    assert not {"transport", "strict_usage"} & set(job["agents"][0]["kwargs"])
    assert job["agents"][0]["kwargs"]["usage_accounting"] == "successful-responses"
    assert job["agents"][0]["kwargs"]["episode_timeout_sec"] == 10800
    subset, _, _ = job_config(output, agent_config=tmp_path / "agent.json",
                             identifiers=["robodojo/press-by-number"], **kwargs)
    assert len(subset["tasks"]) == 50
    multi_episode = output / generated[0]["path"] / "tests/protocol.json"
    write_json(multi_episode, {**json.loads(multi_episode.read_text()), "episodes": 6})
    with pytest.raises(ValueError, match="independent single-episode"):
        job_config(output, agent_config=tmp_path / "agent.json", **kwargs)
    # An inventory without the _random variants must fail before a simulator or model can start.
    write_json(tmp_path / "tasks.json", [e for e in entries if not e["id"].endswith("-random")])
    with pytest.raises(ValueError, match="lacks RoboDojo task"):
        validate_catalog(family.task_source(), config, tmp_path)


def test_robodojo_initialization_rejects_layout_wrap():
    """The planned seed selects a saved layout without wrapping, and the loaded layout is the sampled one."""
    from kinex_eval.task_harness.sim_runtime import validate_initialization

    spec = {"task": {"id": "robodojo/press-by-number"}, "seed": 5, "max_steps": 700,
            "evaluation": {"protocol": "robodojo-v1"}}
    description = {"episode": {"initialization": {"layout_id": 5, "layouts": 10}}}
    assert validate_initialization(spec, description)["layout_id"] == 5
    description["episode"]["initialization"]["layouts"] = 5
    with pytest.raises(ValueError, match="initialization mismatch"):
        validate_initialization(spec, description)
    description["episode"]["initialization"].update(layouts=10, native_eval_seed=0, layout_file="press_5.json",
                                                    layout_sha256="a" * 64)
    spec["evaluation"].update(layout_sampling=True, layout_id=5, native_eval_seed=0, layout_file="press_5.json",
                              layout_sha256="a" * 64)
    validate_initialization(spec, description)
    description["episode"]["initialization"]["layout_sha256"] = "b" * 64
    with pytest.raises(ValueError, match="initialization mismatch"):
        validate_initialization(spec, description)


def test_robodojo_verifier_requires_final_check(tmp_path):
    spec = {"task": {"id": "robodojo/press-by-number"}, "native_task": "press_by_number",
            "seed": 0, "max_steps": 700, "evaluation": {"protocol": "robodojo-v1"}}
    description = {"task": "press_by_number", "seed": 0, "episode": {
        "execution_mode": "stepped", "period_s": .04, "max_steps": 700, "early_stop": True, "configuration": None,
        "scene": {}, "task_id": "robodojo/press-by-number",
        "initialization": {"layout_id": 9, "layouts": 1}}}
    result = {"task": "press_by_number", "seed": 0, "step": 25,
              "time_s": 1., "success": False, "reward": .3, "reason": "stopped", "done": False,
              "final_checked": True}
    record = {"valid": True, "seed": 0, "session": "s", "description": description,
              "terminal": {"id": "s", "episodes": [result]}}
    journal = tmp_path / "episode-results.jsonl"
    def verify():
        journal.write_text(json.dumps(result) + "\n")
        return validate_episode(record, spec=spec, journal=journal)
    assert verify()["score"] == 30
    result["final_checked"] = False
    with pytest.raises(ValueError, match="final check"):
        verify()


def inventory(tasks, path):
    """A prepared kinex-sim inventory: each catalog task with its step limit (max_steps)."""
    entries = [{"id": task["id"], "native_task": task["id"].split("/", 1)[1],
                "max_steps": 300 + index} for index, (task, _) in enumerate(tasks)]
    write_json(path / "tasks.json", entries)
    return {entry["id"]: entry for entry in entries}


def test_a_runtime_extension_adds_to_tasks_without_changing_the_native_protocol(tmp_path, monkeypatch):
    import sys
    from dataclasses import replace
    from types import SimpleNamespace

    from kinex_eval.extensions import load

    class Extension:
        def __init__(self, options):
            assert options == {"device": "policy"}

        def configure_task(self, compose):
            compose["services"]["main"]["volumes"].append("/models:/models:ro")

    monkeypatch.setitem(sys.modules, "kinex_eval_extension_test", SimpleNamespace(Adapter=Extension))
    extension = {"adapter": "kinex_eval_extension_test:Adapter", "options": {"device": "policy"}}
    assert isinstance(load(extension), Extension)
    with pytest.raises(ValueError, match="module:Class"):
        load({"adapter": "kinex_eval_extension_test", "options": {}})
    family = family_loader.load(ROOT, "task07")
    original = family.configuration()
    benchmark = family.configuration().from_dict({**original.as_dict(), "extension": extension}, "robotwin")
    assert replace(benchmark, extension=None) == original and benchmark.as_dict()["extension"] == extension
    tasks = catalog(family.task_source(), benchmark)
    natives = inventory(tasks, tmp_path)
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "kinex-sim/deployment/1", "backend": "robotwin",
                           "image": "sha256:" + "1" * 64, "legacy_tree_required": False,
                           "mounts": [], "benchmark_runtime": RUNTIME_SCHEMA})
    identifier = "robotwin/handover-block-aloha-agilex-hard"
    generate(benchmark, family.task_source(), tmp_path, deployment, tmp_path / "tasks",
             identifiers=[identifier], agent_image="sha256:" + "2" * 64)
    directory = tmp_path / "tasks/01-handover-block-hard"
    protocol = json.loads((directory / "tests/protocol.json").read_text())
    coordinator = json.loads((directory / "environment/sim/coordinator.json").read_text())
    assert protocol["extension"] == coordinator["extension"] == extension
    spec, = protocol["episode_specs"]
    assert (spec["seed"], spec["max_steps"]) == (0, natives[identifier]["max_steps"])
    # Hard offers the reviewed goal and the native instruction; the run names one and compose requires it.
    templates = spec["instruction_templates"]
    assert "instruction_template" not in spec and protocol["instruction_policy"] == "launch"
    assert (templates["catalog"]["policy"], templates["native"]["policy"]) == ("modified", "native")
    compose = yaml.safe_load((directory / "environment/docker-compose.yaml").read_text())
    assert "/models:/models:ro" in compose["services"]["main"]["volumes"]
    assert compose["services"]["sim"]["environment"]["KINEX_EVAL_INSTRUCTIONS"].startswith(
        "${KINEX_EVAL_INSTRUCTIONS:?")
    from kinex_eval.runner import job_config
    monkeypatch.setenv("OPENAI_API_KEY", "offline-test-key")
    kwargs = {"model": "openai/test", "endpoint": "openai/api", "gpu": "0",
              "jobs": tmp_path / "jobs", "name": "offline"}
    with pytest.raises(ValueError, match="--instructions catalog or native"):
        job_config(tmp_path / "tasks", **kwargs)
    _, env, _ = job_config(tmp_path / "tasks", instructions="native", **kwargs)
    assert env["KINEX_EVAL_INSTRUCTIONS"] == "native"
    # A family with fixed language takes no choice.
    fixed = dict(protocol, episode_specs=[{**{k: v for k, v in spec.items() if k != "instruction_templates"},
                                           "instruction_template": templates["native"]}])
    write_json(directory / "tests/protocol.json", fixed)
    with pytest.raises(ValueError, match="only to tasks that offer both"):
        job_config(tmp_path / "tasks", instructions="catalog", **kwargs)


def test_regeneration_retains_the_frozen_extension_and_rejects_another(tmp_path, monkeypatch):
    import sys
    from contextlib import nullcontext
    from types import SimpleNamespace

    from kinex_eval import artifacts, cli, prepare, tasksets

    monkeypatch.setitem(sys.modules, "kinex_eval_extension_test", SimpleNamespace(Adapter=lambda options: options))
    extension = {"adapter": "kinex_eval_extension_test:Adapter", "options": {"device": "policy"}}
    family = family_loader.load(ROOT, "task07")
    benchmark = family.configuration().from_dict({**family.configuration().as_dict(), "extension": extension})
    receipt = tmp_path / "prepared.json"
    write_json(receipt, {"provider": "kinex-sim", "benchmark_config": benchmark.as_dict()})
    seen = []
    monkeypatch.setattr(prepare, "generate_tasks", lambda root, family, prepared, current, **kwargs: (
        seen.append(current), {"taskset": str(tmp_path / "tasks")})[1])
    monkeypatch.setattr(artifacts, "operation_lock", lambda root: nullcontext())
    monkeypatch.setattr(tasksets, "discover", lambda path: [])
    args = cli.parser().parse_args(["--repo", str(ROOT), "generate", "task07", "--prepared", str(receipt)])
    cli.execute(args)
    assert seen == [benchmark]
    args.config = ROOT / "tasks/task07/manifest.yaml"
    with pytest.raises(ValueError, match="extension changed"):
        cli.execute(args)
    assert len(seen) == 1
    # Preparing an extension needs its frozen wheel and an isolated variant, before any image is built.
    extended = SimpleNamespace(__file__=family.__file__, configuration=lambda config=None: benchmark,
                               task_source=family.task_source)
    with pytest.raises(ValueError, match="--extension-wheel"):
        prepare.prepare(ROOT, extended, ROOT, ROOT, variant="policy")
    with pytest.raises(ValueError, match="isolated --variant"):
        prepare.prepare(ROOT, extended, ROOT, ROOT, extension_wheel=tmp_path / "policy.whl")


def test_regeneration_preserves_the_prepared_protocol(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from dataclasses import replace

    from kinex_eval import artifacts, cli, prepare, tasksets

    family = family_loader.load(ROOT, "task02")
    original = family.configuration()
    benchmark = replace(original, protocol=replace(original.protocol, seeds=(7,)))
    receipt = tmp_path / "prepared.json"
    write_json(receipt, {"provider": "kinex-sim", "benchmark_config": benchmark.as_dict()})
    seen = []

    def generate(root, family, prepared, current, **kwargs):
        seen.append(current)
        return {"taskset": str(tmp_path / "tasks")}

    monkeypatch.setattr(prepare, "generate_tasks", generate)
    monkeypatch.setattr(artifacts, "operation_lock", lambda root: nullcontext())
    monkeypatch.setattr(tasksets, "discover", lambda path: [])
    args = cli.parser().parse_args(["--repo", str(ROOT), "generate", "task02",
                                    "--prepared", str(receipt)])
    cli.execute(args)
    assert seen[0].protocol.seeds == (7,)


def test_a_runs_sim_options_pass_through_to_the_launch_and_the_checks(tmp_path):
    """kinex-eval run --sim-KEY VALUE: the owner lays the run's options over each generated episode, the seed and
    configuration for kinex-sim's launch and setup, a declared scene option into the scene, anything else a launch
    option under its own name; the description and the verdict are then checked against that episode."""
    from kinex_eval.task_harness import sim_options
    from kinex_eval.task_harness.sim_runtime import validate_description

    record, spec, journal = native_record(tmp_path, "task01")
    assert sim_options.apply(spec, {}) is spec and sim_options.load({}) == {}
    options = sim_options.load({"KINEX_EVAL_SIM": json.dumps(
        {"config": "v10", "seed": 21, "layout_id": 3, "execution_mode": "realtime", "early_stop": False})})
    run = sim_options.apply(spec, options, scene_options=["split", "layout_id", "style_id"])
    assert (run["seed"], run["configuration"], run["max_steps"]) == (21, "v10", None) and run["seed_from_run"]
    assert run["scene"] == {**(spec.get("scene") or {}), "layout_id": 3} and spec["seed"] == 0
    launch = launch_options(run)
    assert (launch["seed"], launch["configuration"], launch["execution_mode"], launch["early_stop"]) == (
        21, "v10", "realtime", False)
    assert launch["scene"] == run["scene"]
    # A realtime world has no step budget: its episode is described without one, and may run any number of steps.
    realtime = sim_options.apply(spec, {"execution_mode": "realtime"})
    description = record["description"]
    with pytest.raises(ValueError, match="different episode"):
        validate_description(realtime, description)
    description["episode"].update(execution_mode="realtime", max_steps=None)
    assert validate_description(realtime, description) == description["episode"]["initialization"]
    outcome = record["terminal"]["episodes"][0]
    outcome.update(step=spec["max_steps"] + 50, time_s=(spec["max_steps"] + 50) * description["episode"]["period_s"],
                   reason="stopped", done=False)
    journal.write_text(json.dumps(outcome) + "\n")
    result = validate_episode(record, spec=realtime, journal=journal)
    assert result["step_limit"] is None and result["steps"] == spec["max_steps"] + 50
    with pytest.raises(ValueError, match="different episode"):
        validate_episode(record, spec=spec, journal=journal)


def test_sim_arguments_are_split_from_a_runs_and_expand_into_one_job_per_combination(tmp_path, monkeypatch):
    from kinex_eval import cli, runner

    rest, sim = cli.sim_arguments(["run", "task01", "--sim-config", "v10", "-m", "openai/test", "--sim-seed", "20",
                                   "21", "--sim-execution-mode=realtime", "--sim-early-stop"])
    assert rest == ["run", "task01", "-m", "openai/test"]
    assert sim == {"config": ["v10"], "seed": [20, 21], "execution_mode": ["realtime"], "early_stop": [True]}
    with pytest.raises(ValueError, match="repeated"):
        cli.sim_arguments(["run", "--sim-seed", "1", "--sim-seed", "2"])
    tasks = tmp_path / "tasks"
    (tasks / "01-task").mkdir(parents=True)
    (tasks / "01-task/task.toml").write_text("[task]\nname = 'kinex-eval/01-task'\n")
    write_json(tasks / "tasks.json", [{"id": "01-task", "path": "01-task"}])
    monkeypatch.setenv("OPENAI_API_KEY", "offline-test-key")
    options = dict(model="openai/test", gpu="0", jobs=tmp_path / "jobs", name="run")
    plain = runner.run(tasks, dry_run=True, **options)
    assert "KINEX_EVAL_SIM" not in plain["environment"]
    preview = runner.run(tasks, dry_run=True, sim=sim, **options)
    assert [(r["job"]["job_name"], json.loads(r["environment"]["KINEX_EVAL_SIM"])) for r in preview["runs"]] == [
        (f"run-seed-{seed}", {"config": "v10", "seed": seed, "execution_mode": "realtime", "early_stop": True})
        for seed in (20, 21)]
    # A prompt that announces the stepped clock and the stop on success holds for no other episode.
    write_json(tasks / "01-task/tests/protocol.json", {"announce_stop_on_success": True})
    launched = []
    monkeypatch.setattr(runner, "_launch", lambda *args, dry_run=False: launched.append(dry_run) or {"returncode": 0})
    for changed in ({"execution_mode": ["realtime"]}, {"early_stop": [False]}, {"early_stop": ["FALSE"]},
                    {"execution_mode": ["stepped", "realtime"]}):
        with pytest.raises(ValueError, match="announces the stepped clock"):
            runner.run(tasks, sim=changed, **options)
    assert not launched  # a mixed selection starts none of its jobs
    assert runner.run(tasks, dry_run=True, sim={"seed": [20], "execution_mode": ["stepped"], "early_stop": ["TRUE"]},
                      **options)


def test_episodes_pass_configuration_through_without_a_simulator_manifest(tmp_path):
    family = family_loader.load(ROOT, "task01")
    value = family.configuration().as_dict()
    value["environment"]["configuration"] = "v3"
    benchmark = family.configuration().from_dict(value, "robocasa")
    identifiers = [catalog(family.task_source(), benchmark)[0][0]["id"]]
    inventory(catalog(family.task_source(), benchmark), tmp_path)
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "kinex-sim/deployment/1", "backend": "robocasa",
                           "image": "sha256:" + "1" * 64,
                           "benchmark_runtime": RUNTIME_SCHEMA})
    generated = generate(benchmark, family.task_source(), tmp_path, deployment, tmp_path / "tasks",
                         agent_image="sha256:" + "2" * 64, identifiers=identifiers)
    assert len(generated) == benchmark.protocol.episodes
    for task in generated:
        spec, = json.loads((tmp_path / "tasks" / task["path"] / "tests/protocol.json").read_text())["episode_specs"]
        assert spec["configuration"] == "v3" and launch_options(spec)["configuration"] == "v3"


@pytest.mark.parametrize(("name", "count"), FAMILIES.items())
def test_kinex_sim_generates_curated_families(tmp_path, name, count):
    family = family_loader.load(ROOT, name)
    benchmark = family.configuration()
    tasks = catalog(family.task_source(), benchmark)
    assert len(tasks) == count
    natives = inventory(tasks, tmp_path)
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "kinex-sim/deployment/1", "backend": benchmark.backend,
                           "image": "sha256:" + "1" * 64,
                           "asset_directory": str(tmp_path / "assets" / benchmark.backend),
                           "benchmark_runtime": RUNTIME_SCHEMA})
    output = tmp_path / "tasks"
    generated = generate(benchmark, family.task_source(), tmp_path, deployment,
                         output, agent_image="sha256:" + "2" * 64)
    assert len(generated) == count * benchmark.protocol.episodes
    for task, source in tasks:
        directory = output / (source.parent.name + (f"-seed-{benchmark.seeds(task['id'])[0]}" if name == "task01" else ""))
        protocol = json.loads((directory / "tests/protocol.json").read_text())
        spec = protocol["episode_specs"][0]
        assert spec["task"] == task and spec["native_task"] == natives[task["id"]]["native_task"]
        assert spec["seed"] == benchmark.seeds(task["id"])[0]
        # The step limit is the catalog task's in kinex-sim, which kinex-sim also enforces: launch gives none.
        assert spec["max_steps"] == natives[task["id"]]["max_steps"]
        options = launch_options(spec, recording=tmp_path / "recording")
        assert options["execution_mode"] == "stepped" and options["early_stop"] is True
        assert not set(options) & {"max_steps", "randomize", "record_sync", "record_final_frame", "stop_on_success"}
        assert options.get("scene", {}) == benchmark.environment.get("scene", {})
        assert options["record_size"] == ("720x720" if name == "task02" else "960x720")
        compose = yaml.safe_load((directory / "environment/docker-compose.yaml").read_text())
        mount, = [v for v in compose["services"]["sim"]["volumes"] if isinstance(v, dict)]
        # A simulator variant such as robotwin-plus mounts the asset store it shares.
        assert mount == {"source": str(tmp_path / "assets" / benchmark.backend),
                         "target": f"/opt/kinex-assets/{BACKENDS[benchmark.backend].assets or benchmark.backend}",
                         "type": "bind",
                         "read_only": True, "bind": {"create_host_path": False}}
        assert mount["source"] not in str(compose["services"]["main"])
        env = compose["services"]["main"]["environment"]
        assert env["ROS_SECURITY_STRATEGY"] == "Enforce"
        assert env["RMW_IMPLEMENTATION"] == "rmw_cyclonedds_cpp"
        assert compose["services"]["sim"]["healthcheck"]["retries"] == (420 if name == "task05" else 180)
        prompt = adapt_instruction((directory / "steps/episode_01/instruction.md").read_text())
        assert "await world.now()" in prompt
        # Every family's prompt is the same self-contained template: no harness.md or saved-resource guidance.
        assert "harness.md" not in prompt and "tools/" not in prompt
        if name == "task01":
            assert "configuration" not in options
        assert tomllib.loads((directory / "task.toml").read_text())["metadata"]["provider"] == "kinex-sim"


def test_task03_hard_plan_generates_the_hard_catalog_tasks(tmp_path):
    """The Hard plan's episodes launch kinex-sim's -hard entries at seed 0, with their step limits and goals."""
    family = family_loader.load(ROOT, "task03")
    benchmark = family.configuration(TWIN_HARD)
    tasks = catalog(family.task_source(), benchmark)
    natives = inventory(tasks, tmp_path)
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "kinex-sim/deployment/1", "backend": "robotwin",
                           "image": "sha256:" + "1" * 64, "benchmark_runtime": RUNTIME_SCHEMA})
    identifiers = ["robotwin/handover-block-aloha-agilex-hard", "robotwin/adjust-bottle-aloha-agilex-hard"]
    generated = generate(benchmark, family.task_source(), tmp_path, deployment, tmp_path / "tasks",
                         identifiers=identifiers, agent_image="sha256:" + "2" * 64)
    assert [task["id"] for task in generated] == identifiers
    for identifier, slug in zip(identifiers, ("01-handover-block-hard", "11-adjust-bottle-hard")):
        protocol = json.loads((tmp_path / "tasks" / slug / "tests/protocol.json").read_text())
        spec, = protocol["episode_specs"]
        assert (spec["task"]["id"], spec["launch_task"], spec["seed"]) == (identifier, identifier, 0)
        assert spec["max_steps"] == natives[identifier]["max_steps"]
        assert spec["instruction_template"]["policy"] == protocol["instruction_policy"] == "modified"
        assert spec["instruction_template"]["bindings"] == benchmark.protocol.instruction_bindings.get(identifier, {})
    assert set(spec["instruction_template"]["bindings"]) == {"bottle_description", "side"}


def test_a_scene_that_changes_on_the_way_has_more_steps_and_a_supplement(tmp_path, monkeypatch):
    """A family may name kinex-sim's event (or leave it to the run), the steps that kinex-sim adds for it and a
    paragraph after the goal, which stays when a run chooses the native instruction."""
    from kinex_eval.task_harness import sim_options
    from kinex_eval.task_harness.instructions import resolve_instruction
    from kinex_eval.task_harness.sim_runtime import episode_spec, public_task

    family = family_loader.load(ROOT, "task07")
    supplement = "If the destination is occupied, put the object on the empty table beside it."
    value = family.configuration().as_dict()
    value["environment"].update(scene={"event": "occupied"}, extra_steps=750, supplement=supplement)
    benchmark = family.configuration().from_dict(value, "robotwin")
    natives = inventory(catalog(family.task_source(), benchmark), tmp_path)
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "kinex-sim/deployment/1", "backend": "robotwin",
                           "image": "sha256:" + "1" * 64, "benchmark_runtime": RUNTIME_SCHEMA})
    identifier = "robotwin/handover-block-aloha-agilex-hard"
    generated, = generate(benchmark, family.task_source(), tmp_path, deployment, tmp_path / "tasks",
                          identifiers=[identifier], agent_image="sha256:" + "2" * 64)
    spec, = json.loads((tmp_path / "tasks" / generated["path"] / "tests/protocol.json").read_text())["episode_specs"]
    assert spec["max_steps"] == natives[identifier]["max_steps"] + 750
    assert launch_options(spec)["scene"] == {"event": "occupied"}
    run = sim_options.apply({**spec, "scene": {}}, {"event": "target"}, scene_options=["event"])
    assert run["scene"] == {"event": "target"} and run["max_steps"] == spec["max_steps"]
    for choice, goal in (("catalog", spec["task"]["instruction"]), ("native", "Pass the block over")):
        monkeypatch.setenv("KINEX_EVAL_INSTRUCTIONS", choice)
        chosen = episode_spec(spec)
        resolved = resolve_instruction(chosen, {"task": public_task(chosen, {"instruction": "Pass the block over"})})
        assert resolved["instruction"] == goal
        assert resolved["prompt"].startswith(f"{goal}\n\n{supplement}\n\n`await world.now()`")
    for change in ({"extra_steps": 0}, {"extra_steps": True}, {"supplement": " "}, {"supplement": "Two\nlines."},
                   {"supplement": "Use {side}."}, {"scene": {"event": ""}}, {"scene": {"split": "target"}},
                   {"extra_steps": None}):
        environment = {key: item for key, item in {**value["environment"], **change}.items() if item is not None}
        with pytest.raises(ValueError, match="environment"):
            family.configuration().from_dict({**value, "environment": environment}, "robotwin")


def test_kinex_sim_requires_a_catalog_step_limit(tmp_path):
    """A stepped evaluation needs each task's kinex-sim step limit; one the catalog lacks fails preparation."""
    family = family_loader.load(ROOT, "task02")
    benchmark = family.configuration()
    tasks = catalog(family.task_source(), benchmark)
    inventory(tasks, tmp_path)
    entries = json.loads((tmp_path / "tasks.json").read_text())
    del entries[0]["max_steps"]
    write_json(tmp_path / "tasks.json", entries)
    with pytest.raises(ValueError, match="no step limit"):
        validate_catalog(family.task_source(), benchmark, tmp_path)


def test_kinex_sim_requires_the_selected_task(tmp_path):
    family = family_loader.load(ROOT, "task01")
    benchmark = family.configuration()
    tasks = catalog(family.task_source(), benchmark)
    inventory(tasks, tmp_path)
    entries = json.loads((tmp_path / "tasks.json").read_text())
    entries.pop(0)
    write_json(tmp_path / "tasks.json", entries)
    with pytest.raises(ValueError, match="curated task:"):
        validate_catalog(family.task_source(), benchmark, tmp_path)


# What each backend resolves at reset, as kinex-sim describes it (RoboCasa's kitchen follows the split).
INITIALIZATION = {
    "libero": {"init_state_index": 0, "initialization_frames": 5},
    "robotwin": {"native_seed": 100000},
    "robotwin-plus": {"native_seed": 100000},
    "robodojo": {"layout_id": 7, "layouts": 2},
    "behavior": {"instance": 3},
}


def described(spec, period, initialization):
    """kinex-sim's task description of the spec's episode (kinex-sim describe)."""
    return {"task": spec["native_task"], "seed": spec["seed"], "instruction": spec["task"]["instruction"],
            "episode": {"execution_mode": "stepped", "period_s": period, "max_steps": spec["max_steps"],
                        "early_stop": True, "configuration": spec.get("configuration"),
                        "scene": spec.get("scene") or {}, "initialization": initialization, "recording": None,
                        "run": "native", "task_id": spec["task"]["id"], "source_revision": "a" * 40}}


def native_record(tmp_path, name="task02", task_id=None):
    family = family_loader.load(ROOT, name)
    benchmark = family.configuration()
    task = next(task for task, _ in catalog(family.task_source(), benchmark) if task_id in (None, task["id"]))
    native = task["id"].split("/", 1)[1]
    maximum, period = 600, PERIODS[benchmark.backend]
    spec = {"task": task, "native_task": native, "seed": 0, "max_steps": maximum, "provider": "kinex-sim",
            "instruction_template": {"policy": "native", "bindings": {}, "prompt": ""}}
    outcome = {"task": native, "seed": 0, "step": maximum,
               "time_s": maximum * period, "success": False, "reward": 0.,
               "done": True, "reason": "timeout"}
    if "scene" in benchmark.environment:
        spec["scene"] = benchmark.environment["scene"]
    initialization = copy.deepcopy(INITIALIZATION.get(benchmark.backend, {}))
    if benchmark.backend == "robocasa":
        kitchen = 2 if spec["scene"]["split"] == "target" else 12
        initialization = {"split": spec["scene"]["split"], "layout_id": kitchen, "style_id": kitchen}
        outcome.update(initialization)
    record = {"valid": True, "seed": 0, "session": "native", "description": described(spec, period, initialization),
              "terminal": {"id": "native", "episodes": [outcome]}}
    journal = tmp_path / "episode-results.jsonl"
    journal.write_text(json.dumps(outcome) + "\n")
    return record, spec, journal


@pytest.mark.parametrize("change", [{"split": "pretrain"}, {"layout_id": 11}, {"style_id": 3},
                                    {"layout_id": None}])
def test_robocasa_rejects_wrong_or_missing_scene_evidence(tmp_path, change):
    """The episode record's kitchen is the one kinex-sim described, which the split allows."""
    record, spec, journal = native_record(tmp_path, "task01")
    spec["scene"] = {"split": "target"}
    kitchen = {"split": "target", "layout_id": 2, "style_id": 2}
    record["description"]["episode"].update(scene=spec["scene"], initialization=dict(kitchen))
    outcome = record["terminal"]["episodes"][0]
    outcome.update(kitchen)
    journal.write_text(json.dumps(outcome) + "\n")
    result = validate_episode(record, spec=spec, journal=journal)
    assert result["scene"] == kitchen
    outcome.update(change)
    journal.write_text(json.dumps(outcome) + "\n")
    with pytest.raises(ValueError, match="different kitchen"):
        validate_episode(record, spec=spec, journal=journal)
    record["description"]["episode"]["initialization"].update(change)
    with pytest.raises(ValueError, match="initialization mismatch|different kitchen"):
        validate_episode(record, spec=spec, journal=journal)


@pytest.mark.parametrize("name", FAMILIES)
@pytest.mark.parametrize("reason", ["max_steps", "timeout"])
def test_kinex_sim_native_failure_is_a_valid_result(tmp_path, name, reason):
    record, spec, journal = native_record(tmp_path, name)
    record["terminal"]["episodes"][0]["reason"] = reason
    journal.write_text(json.dumps(record["terminal"]["episodes"][0]) + "\n")
    result = validate_episode(record, spec=spec, journal=journal)
    assert result["success"] is False
    assert result["steps"] == result["step_limit"] == spec["max_steps"]
    assert result["reason"] == "step_limit"


def test_kinex_sim_reports_behavior_partial_credit(tmp_path):
    record, spec, journal = native_record(tmp_path, "task05")
    outcome = record["terminal"]["episodes"][0]
    outcome["q_score"] = .25
    journal.write_text(json.dumps(outcome) + "\n")
    assert validate_episode(record, spec=spec, journal=journal)["q_score"] == .25


def test_an_events_verdict_comes_with_the_change_and_the_native_one(tmp_path):
    record, spec, journal = native_record(tmp_path, "task07")
    spec["scene"] = record["description"]["episode"]["scene"] = {"event": "dropped"}
    event = {"kind": "dropped", "fired": {"step": 210}, "solved_step": None, "waits": None, "solved_after_s": None}

    def verify(**change):
        outcome = {**record["terminal"]["episodes"][0], "event": event, "native_success": True, **change}
        journal.write_text(json.dumps(outcome) + "\n")
        return validate_episode({**record, "terminal": {"id": "native", "episodes": [outcome]}}, spec=spec,
                                journal=journal)

    result = verify()
    assert (result["success"], result["native_success"], result["event"]) == (False, True, event)
    for change in ({"event": None}, {"event": {**event, "kind": "target"}}, {"native_success": None}):
        with pytest.raises(ValueError, match="lacks the scene's event"):
            verify(**change)


@pytest.mark.parametrize("field,value", [("seed", 1),
                                         ("step", 599), ("time_s", 31.),
                                         ("task", "other"), ("reason", "reset"),
                                         ("reason", "error"), ("error", "measures failed")])
def test_kinex_sim_rejects_inconsistent_native_outcomes(tmp_path, field, value):
    record, spec, journal = native_record(tmp_path)
    outcome = record["terminal"]["episodes"][0]
    outcome[field] = value
    journal.write_text(json.dumps(outcome) + "\n")
    with pytest.raises(ValueError):
        validate_episode(record, spec=spec, journal=journal)


def test_a_held_episode_must_reach_its_end(tmp_path):
    """An episode its agent left is stopped only when it is not held; a held one runs on to its end."""
    record, spec, journal = native_record(tmp_path, "task01")
    outcome = record["terminal"]["episodes"][0]
    outcome.update(step=120, time_s=120 * PERIODS["robocasa"], reason="stopped", done=False)
    journal.write_text(json.dumps(outcome) + "\n")
    assert validate_episode(record, spec=spec, journal=journal)["reason"] == "stopped"
    with pytest.raises(ValueError, match="stopped a held episode"):
        validate_episode(record, spec={**spec, "hold_to_step_limit": True}, journal=journal)


@pytest.mark.parametrize(("name", "change"), [
    ("task02", {"init_state_index": 1}), ("task03", {"native_seed": None}), ("task03", {"native_seed": -1}),
    ("task03", {"extra": 1}),
    ("task05", {"instance": None}), ("task01", {"layout_id": 3}), ("task01", {"split": "target"}),
])
def test_kinex_sim_rejects_a_different_initialization(tmp_path, name, change):
    record, spec, journal = native_record(tmp_path, name)
    record["description"]["episode"]["initialization"].update(change)
    with pytest.raises(ValueError, match="initialization mismatch"):
        validate_episode(record, spec=spec, journal=journal)


def test_kinex_sim_rejects_a_described_budget_other_than_the_specs(tmp_path):
    record, spec, journal = native_record(tmp_path)
    record["description"]["episode"]["max_steps"] = 601
    with pytest.raises(ValueError, match="different episode: max_steps"):
        validate_episode(record, spec=spec, journal=journal)


@pytest.mark.parametrize("change", [
    {"task": "other"}, {"seed": 3}, {"episode": {"execution_mode": "realtime"}}, {"episode": {"max_steps": None}},
    {"episode": {"early_stop": False}}, {"episode": {"task_id": "libero/other"}}, {"episode": {"period_s": .1}},
    {"episode": {"configuration": "osc"}}, {"episode": {"initialization": {"init_state_index": 2}}}])
def test_the_described_episode_must_be_the_specs_before_a_model_call(tmp_path, change):
    """The coordinator checks kinex-sim's description of the launched episode before the agent sees it."""
    from kinex_eval.task_harness.sim_runtime import validate_description

    record, spec, _ = native_record(tmp_path)
    description = record["description"]
    assert validate_description(spec, description) == description["episode"]["initialization"]
    for key, value in change.items():
        if key == "episode":
            description["episode"].update(value)
        else:
            description[key] = value
    with pytest.raises(ValueError):
        validate_description(spec, description)
    with pytest.raises(ValueError, match="predates"):
        validate_description(spec, {"task": spec["native_task"], "seed": 0})


def test_kinex_sim_records_one_episode_per_run(tmp_path):
    record, spec, journal = native_record(tmp_path)
    duplicate = copy.deepcopy(record["terminal"]["episodes"][0])
    record["terminal"]["episodes"].append(duplicate)
    journal.write_text("".join(json.dumps(v) + "\n" for v in record["terminal"]["episodes"]))
    with pytest.raises(ValueError, match="more than one episode"):
        validate_episode(record, spec=spec, journal=journal)


def test_kinex_sim_rejects_a_different_native_control_frequency(tmp_path):
    record, spec, journal = native_record(tmp_path)
    record["description"]["episode"]["period_s"] = .1
    record["terminal"]["episodes"][0]["time_s"] = 60.
    journal.write_text(json.dumps(record["terminal"]["episodes"][0]) + "\n")
    with pytest.raises(ValueError, match="control period"):
        validate_episode(record, spec=spec, journal=journal)


def test_kinex_sim_security_signs_only_public_device_permissions(tmp_path):
    profiles = [{"operations": {
        "now": {"endpoint": "/world/now", "transport": "service", "direction": "input"},
        "wait": {"endpoint": "/world/wait", "transport": "service", "direction": "input"},
        "reset": {"endpoint": "/world/reset", "transport": "service", "direction": "input"},
        "move": {"endpoint": "/left_arm/move", "transport": "action", "direction": "input"},
    }}]
    publish, subscribe = device_permissions(profiles)
    for service in ("send_goal", "get_result", "cancel_goal"):
        assert f"rq/left_arm/move/_action/{service}Request" in publish
        assert f"rr/left_arm/move/_action/{service}Reply" in subscribe
    assert {"rt/left_arm/move/_action/feedback", "rt/left_arm/move/_action/status"} <= subscribe
    assert {"rq/world/nowRequest", "rq/world/waitRequest"} <= publish
    assert "rt/clock" in subscribe and "rt/clock" not in publish
    assert not any("reset" in value or "spectator" in value or "world/get_parameters" in value
                   for value in publish | subscribe)
    private, public = tmp_path / "private", tmp_path / "public"
    env = create(private, public, profiles)
    assert env["ROS_SECURITY_ENCLAVE_OVERRIDE"] == "/owner"
    assert not (public / "enclaves/owner").exists()
    assert not list(public.rglob("ca.key"))
    enclave = public / "enclaves/agent"
    verified = subprocess.run(["openssl", "smime", "-verify", "-in", str(enclave / "permissions.p7s"),
                               "-CAfile", str(enclave / "permissions_ca.cert.pem")],
                              capture_output=True, text=True, check=True)
    xml = ET.fromstring(verified.stdout[verified.stdout.index("<dds>"):])
    assert xml.findtext("permissions/grant/default") == "DENY"


def test_kinex_sim_companion_catalog_covers_all_selected_tasks(tmp_path):
    if not (ROS / "pixi.lock").exists():
        pytest.skip("requires the kinex-sim companion")
    from kinex_sim.catalog import tasks

    for name in FAMILIES:
        family = family_loader.load(ROOT, name)
        benchmark = family.configuration()
        write_json(tmp_path / "tasks.json", list(tasks(ROS, benchmark.backend).values()))
        selected, entries = validate_catalog(family.task_source(), benchmark, tmp_path)
        assert len(selected) == FAMILIES[name]
        # Each task's budget is its kinex-sim catalog step limit, upstream's evaluation horizon.
        limits = [entries[task["id"]]["max_steps"] for task, _ in selected]
        assert (min(limits), max(limits)) == {"task01": (450, 4350), "task02": (600, 600), "task03": (400, 1700),
                                              "task05": (5868, 39091), "task07": (600, 2550),
                                              "task08": (400, 1700)}[name]
    # task03's Hard plan runs kinex-sim's -hard entries, whose step limits are their own.
    family = family_loader.load(ROOT, "task03")
    hard = family.configuration(TWIN_HARD)
    write_json(tmp_path / "tasks.json", list(tasks(ROS, hard.backend).values()))
    selected, entries = validate_catalog(family.task_source(), hard, tmp_path)
    limits = [entries[task["id"]]["max_steps"] for task, _ in selected]
    assert len(selected) == 50 and (min(limits), max(limits)) == (600, 2550)


@pytest.mark.parametrize(("family", "policy", "configuration"), [
    ("task02", "native", None), ("task04", "native_detailed", "default"), ("task04", "native_detailed", None),
    ("task03", "modified", None), ("task07", "catalog", None), ("task08", "native", None)])
def test_kinex_sim_coordinator_projects_public_devices_and_preserves_native_evidence(
        tmp_path, monkeypatch, family, policy, configuration):
    import sys
    from types import SimpleNamespace

    pytest.importorskip("kinex_sim")
    if not (ROS / "pixi.lock").exists():
        pytest.skip("requires the kinex-sim companion")
    from kinex_sim.catalog import robots
    from kinex_sim.runs import api

    from kinex_eval.agent_adapters.kinex.workspace import prepare
    from kinex_eval.io import read_json
    from kinex_eval.task_harness.coordinator import Coordinator
    from kinex_eval.task_harness.instructions import MARKER
    from kinex_eval.workspace import prepare as prepare_workspace

    selectable = family in ("task07", "task08")
    bound = {"modified": "robotwin/adjust-bottle-aloha-agilex",
             "catalog": "robotwin/adjust-bottle-aloha-agilex-hard"}.get(policy)
    record, spec, journal = native_record(tmp_path, family, bound)
    goal = spec["task"]["instruction"]
    bindings = family_loader.load(ROOT, family).configuration().protocol.instruction_bindings.get(bound, {})
    template = {"bindings": bindings, "prompt": MARKER + goal}
    if selectable:
        # A launch-selected episode carries both templates; the run's choice selects one.
        spec.pop("instruction_template")
        spec["instruction_templates"] = {"catalog": {"policy": "modified", **template},
                                         "native": {"policy": "native", **template}}
        monkeypatch.setenv("KINEX_EVAL_INSTRUCTIONS", policy)
    else:
        spec["instruction_template"] = {"policy": policy, **template}
    description = record["description"]
    native = "Complete the specified motion."
    description["instruction"] = native
    expected = native
    if bound:
        # A reviewed goal binds the public scene facts kinex-sim states beside its instruction.
        description["context"] = {"assigned_arm": "left", "target_side": "left",
                                   "bottle": {"name": "bottle", "description": "green bottle with a white cap"}}
        expected = goal.format(bottle_description="green bottle with a white cap", side="left")
    if policy == "native_detailed":
        revision = "a" * 40
        spec["source_identities"] = {"manifest": {"source_revision": revision}}
        description["episode"]["source_revision"] = revision
        description["detailed_instruction"] = "## Scoring\nOfficial criteria."
        expected += "\n\n" + description["detailed_instruction"]
    managed = {"id": "native", "run_file": str(tmp_path / "run.json"),
               "state": "stopped", "exit_code": 0}
    calls = []

    def launch(task, **kwargs):
        assert os.environ["ROS_SECURITY_ENCLAVE_OVERRIDE"] == "/owner"
        calls.append((task, kwargs["options"]))
        return managed, SimpleNamespace(wait=lambda **_: 0)

    original_setup = robots.setup
    exported = {}
    if configuration:
        spec["configuration"] = configuration

    def setup(selection, directory, **kwargs):
        assert selection == spec["task"]["id"] and kwargs["seed"] == spec["seed"]
        assert kwargs["configuration"] == configuration
        result = original_setup(selection, directory, **kwargs)
        for path in (directory / ".kinex/devices").glob("*/profile.yaml"):
            profile = yaml.safe_load(path.read_text())
            profile["operations"].pop("reset", None)
            exported[path.relative_to(directory)] = profile
        return result

    monkeypatch.setattr(robots, "setup", setup)
    monkeypatch.setattr(api, "launch", launch)
    monkeypatch.setattr(api, "describe", lambda domain, **_: copy.deepcopy(description))
    monkeypatch.setattr(api, "stop", lambda *_, **__: managed)
    monkeypatch.setattr(api, "judge", lambda *_, **__: record["terminal"])
    config = {"provider": "kinex-sim", "runtime_root": str(ROS), "episodes": [spec]}
    signed = []
    if family == "task07":
        # A runtime extension's model device joins the episode's public profiles before they are signed.
        from kinex_eval.task_harness import ros_security

        class Extension:
            def __init__(self, options):
                self.name = options["device"]

            def configure_public(self, public, *, domain_id):
                assert (public / ".kinex/devices/left_arm/profile.yaml").is_file()
                profile = public / f".kinex/devices/{self.name}/profile.yaml"
                profile.parent.mkdir()
                profile.write_text(yaml.safe_dump({"operations": {
                    "infer": {"endpoint": f"/{self.name}/infer", "transport": "service", "direction": "input"},
                    "reset": {"endpoint": f"/{self.name}/reset", "transport": "service", "direction": "input"}}}))
                # The agent sees the extension's device with the simulator's, reset removed as from every profile.
                exported[profile.relative_to(public)] = {"operations": {
                    "infer": {"endpoint": f"/{self.name}/infer", "transport": "service", "direction": "input"}}}

        original_create = ros_security.create
        monkeypatch.setattr(ros_security, "create", lambda private, public, profiles: (
            signed.append(profiles), original_create(private, public, profiles))[1])
        monkeypatch.setitem(sys.modules, "kinex_eval_extension_test", SimpleNamespace(Adapter=Extension))
        config["extension"] = {"adapter": "kinex_eval_extension_test:Adapter", "options": {"device": "policy"}}
    coordinator = Coordinator(config, tmp_path / "state",
                              options={"config": configuration} if configuration else {})
    coordinator.start_next()
    if family == "task07":
        assert {"/policy/infer"} <= {operation["endpoint"] for profile in signed[0]
                                     for operation in profile["operations"].values()}
    workspace = tmp_path / "workspace"
    (workspace / ".kinex/python").mkdir(parents=True)
    (workspace / ".kinex/python/receipt").write_text("prepared")
    prepare_workspace(coordinator.public, workspace)
    info = prepare(coordinator.public, workspace)
    assert (workspace / "instruction.md").read_text() == expected
    assert bool((workspace / "harness.md").read_text()) == (policy != "native_detailed")
    assert info["provider"] == "kinex-sim" and "seed" not in info
    assert (workspace / ".kinex/python/receipt").read_text() == "prepared"
    assert read_json(workspace / ".kinex/kinex.json")["python"]["provider"] == "ros-jazzy"
    projected = {path.relative_to(workspace): yaml.safe_load(path.read_text())
                 for path in (workspace / ".kinex/devices").glob("*/profile.yaml")}
    assert projected and projected == exported
    assert "configuration" not in calls[0][1]
    if configuration:
        effective = read_json(coordinator.private / "sim.json")
        assert effective["options"] == {"config": configuration}
        spec, = effective["episodes"]
        assert spec["configuration"] is None
    result = coordinator.finish(1)
    assert result["valid"] and "max_steps" not in calls[0][1] and calls[0][1]["early_stop"] is True
    assert result.get("instructions") == (policy if selectable else None)
    retained = coordinator.private / "episode_01/evidence/episode-results.jsonl"
    assert retained.read_bytes() == journal.read_bytes()
    assert (retained.parent / "instruction.json").is_file()
    # kinex-sim's description is owner evidence beside the outcomes; the agent got its instructions only.
    assert json.loads((retained.parent / "episode-description.json").read_text()) == description
    assert "episode" not in (workspace / "instruction.md").read_text()
    assert validate_episode(result, spec=spec, journal=retained)["success"] is False
    coordinator.close()


def test_kinex_sim_recording_checks_decoded_frames_and_preserves_drop_count(tmp_path):
    from kinex_eval.task_harness.sim_recording import recording_status

    if not all(shutil.which(name) for name in ("ffmpeg", "ffprobe")):
        pytest.skip("requires FFmpeg")
    video = tmp_path / "spectator.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=32x32:rate=10",
                    "-frames:v", "3", "-c:v", "libx264", "-threads", "1", str(video)], check=True)
    manifest = {"schema": "kinex-sim/recording/1", "state": "complete", "views": {
        "front": {"received": 5, "dropped": 2, "segments": [{"file": video.name,
                    "frames": 3, "width": 32, "height": 32, "fps": 10}]}}}
    write_json(tmp_path / "recording.json", manifest)
    result = recording_status(tmp_path, required_views=("front",))
    assert result["complete"] and result["encoder_queue_drops"] == 2
    assert result["lossless"] is False
    assert not recording_status(tmp_path, required_views=("missing",))["complete"]
    manifest["views"]["front"]["segments"][0]["frames"] = 4
    write_json(tmp_path / "recording.json", manifest)
    assert not recording_status(tmp_path)["complete"]
    video.write_bytes(b"truncated")
    assert not recording_status(tmp_path)["complete"]
