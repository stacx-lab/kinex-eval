"""rosbridge family generation, privacy and authoritative episode evidence contracts."""

import json
import sys
from pathlib import Path

import pytest
import yaml

from rlebench2.family_loader import load
from rlebench2.io import read_json, write_json
from rlebench2.task_harness import RUNTIME_SCHEMA
from rlebench2.task_harness.catalog import catalog, load_catalog

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("policy", ["original_native", "modified"])
@pytest.mark.parametrize("object_name", ["red bottle", "blue cup"])
def test_catalog_goal_is_bound_before_model_call_without_native_appendix(policy, object_name):
    from rlebench2.task_harness.instructions import MARKER, resolve_instruction

    goal = "Lift the {target} and return home."
    native = f"Pick up the {object_name} by 10 cm."
    spec = {"task": {"id": "robodojo/general-pickup", "instruction": goal},
            "instruction_template": {"policy": policy, "bindings": {"target": "target"},
                                     "prompt": MARKER + goal}}
    public = {"task": {"id": spec["task"]["id"], "native_instruction": native,
                       "context": {"target": object_name}}}
    resolved = resolve_instruction(spec, public)
    assert resolved["instruction"] == resolved["prompt"] == f"Lift the {object_name} and return home."
    assert resolved["native_instruction"] == native
    assert resolved["source"] == "catalog"
    public["task"]["id"] = "robodojo/other"
    with pytest.raises(ValueError, match="different task"):
        resolve_instruction(spec, public)


@pytest.mark.parametrize("bad", ["", "Complete the benchmark task: play Xylophone.",
                                "Pick up the <target>.", "Put {object} in the bowl."])
def test_unresolved_or_placeholder_goals_cannot_reach_a_model(bad):
    from rlebench2.task_harness.instructions import MARKER, resolve_instruction

    spec = {"task": {"id": "robotwin/example", "instruction": bad},
            "instruction_template": {"policy": "original_native", "bindings": {},
                                     "prompt": MARKER + bad}}
    public = {"task": {"id": "robotwin/example", "native_instruction": "", "context": {}}}
    with pytest.raises(ValueError):
        resolve_instruction(spec, public)


@pytest.mark.parametrize("policy", ["original_native", "modified"])
@pytest.mark.parametrize("native", [None, "", "Do a different task.", "Pick <target>."])
def test_static_catalog_goal_does_not_depend_on_native_language(policy, native):
    from rlebench2.task_harness.instructions import MARKER, resolve_instruction

    task = {"id": "robocasa/example", "instruction": "Put the apple in the bowl."}
    spec = {"task": task, "instruction_template": {"policy": policy, "bindings": {},
                                                    "prompt": MARKER + task["instruction"]}}
    public = {"task": {"id": task["id"], "instruction": "Ignored catalog fallback", "context": {}}}
    if native is not None:
        public["task"]["native_instruction"] = native
    result = resolve_instruction(spec, public)
    assert result["instruction"] == result["prompt"] == task["instruction"]


@pytest.mark.parametrize("native", ["Navigate to the sink.", "Navigate to the stove.", None, "", "Pick {object}."])
def test_native_goal_uses_initialized_language_without_catalog_fallback(native):
    from rlebench2.task_harness.instructions import MARKER, resolve_instruction

    task = {"id": "robocasa/navigate-kitchen", "instruction": "Navigate to the requested fixture."}
    spec = {"task": task, "instruction_template": {"policy": "native", "bindings": {},
                                                    "prompt": MARKER + task["instruction"]}}
    public = {"task": {"id": task["id"], "native_instruction": native, "context": {}}}
    if native is None or not native or "{" in native:
        with pytest.raises(ValueError):
            resolve_instruction(spec, public)
    else:
        resolved = resolve_instruction(spec, public)
        assert resolved["instruction"] == resolved["prompt"] == native
        assert resolved["source"] == "native"


@pytest.mark.parametrize("goal,bindings", [
    ("Pick {target}.", {}), ("Pick the apple.", {"target": "target"}),
    ("Pick {target.name}.", {"target": "target"}),
    ("Pick {target!r}.", {"target": "target"}),
    ("Pick {target:10}.", {"target": "target"}),
    ("Pick <target>.", {}), ("Pick {{target}}.", {}),
])
def test_instruction_field_contract_is_checked_before_startup(goal, bindings):
    from rlebench2.task_harness.instructions import validate_bindings

    with pytest.raises(ValueError):
        validate_bindings(goal, bindings)


@pytest.mark.parametrize("side,color", [("left", "green"), ("right", "blue")])
def test_episode_goal_resolves_public_sample_without_private_state(side, color):
    from rlebench2.task_harness.instructions import MARKER, resolve_instruction

    goal = "Pick up the {bottle_description} with the {arm} arm and hold it on the {side} side."
    spec = {"task": {"id": "robotwin/adjust-bottle-aloha-agilex", "instruction": goal},
            "instruction_template": {"policy": "modified", "prompt": MARKER + goal,
                                     "bindings": {"bottle_description": "bottle.description",
                                                  "arm": "assigned_arm", "side": "target_side"}}}
    public = {"task": {"id": spec["task"]["id"], "native_instruction": "", "context": {"bottle": {"description": f"{color} bottle"},
                                   "assigned_arm": side, "target_side": side}}}
    result = resolve_instruction(spec, public)
    assert result["instruction"] == f"Pick up the {color} bottle with the {side} arm and hold it on the {side} side."
    assert result["prompt"] == result["instruction"]
    assert result["template"] == goal and result["bindings"]["arm"] == side
    del public["task"]["context"]["bottle"]
    with pytest.raises(ValueError, match="Missing public instruction binding"):
        resolve_instruction(spec, public)


@pytest.mark.parametrize("a,b", [("brown cylinder", "teal toy car"), ("red can", "blue cup")])
def test_object_goal_uses_roles_without_exposing_placeholders(a, b):
    from rlebench2.task_harness.instructions import MARKER, resolve_instruction

    goal = "Set the {movable} left of the {reference}. Release the {movable}."
    spec = {"task": {"id": "robotwin/place-a2b-left-aloha-agilex", "instruction": goal},
            "instruction_template": {"policy": "modified", "prompt": MARKER + "Goal: " + goal,
                                     "bindings": {"movable": "objects.A.description",
                                                  "reference": "objects.B.description"}}}
    public = {"task": {"id": spec["task"]["id"], "native_instruction": "", "context": {"objects": {"A": {"description": a}, "B": {"description": b}}}}}
    assert resolve_instruction(spec, public)["instruction"] == f"Set the {a} left of the {b}. Release the {a}."
    public["task"]["context"]["objects"]["A"]["description"] = "{unresolved}"
    with pytest.raises(ValueError, match="binding"):
        resolve_instruction(spec, public)


def test_agent_instruction_uses_current_owner_export_and_preserves_plain_tasks():
    import asyncio
    from types import SimpleNamespace

    from rlebench2.agent_adapters.instructions import MARKER, agent_instruction

    class Environment:
        calls = 0
        record = {"prompt_template": MARKER + "Pick {object}", "prompt": "Pick the blue bottle"}

        async def exec(self, *args, **kwargs):
            self.calls += 1
            return SimpleNamespace(return_code=0, stdout=json.dumps(self.record))

    env = Environment()
    original = "Native task goal.\nUse exactly the existing workflow.\n"
    assert asyncio.run(agent_instruction(original, env)) == original
    assert env.calls == 0
    assert asyncio.run(agent_instruction(env.record["prompt_template"], env)) == "Pick the blue bottle"
    env.record["prompt"] = "Pick the red cup"
    assert asyncio.run(agent_instruction(env.record["prompt_template"], env)) == "Pick the red cup"
    with pytest.raises(ValueError, match="different task"):
        asyncio.run(agent_instruction(MARKER + "A different task", env))


def test_codex_resolves_instruction_before_stock_run(tmp_path, monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from harbor.agents.installed.codex import Codex

    from rlebench2.agent_adapters.codex import CodexAgent
    from rlebench2.task_harness.instructions import MARKER

    calls = []

    async def stock_run(self, instruction, environment, context):
        calls.append(instruction)

    class Environment:
        async def exec(self, *args, **kwargs):
            return SimpleNamespace(return_code=0, stdout=json.dumps({
                "prompt_template": MARKER + "Pick {object}",
                "prompt": "Pick the green bottle."}))

    monkeypatch.setattr(Codex, "run", stock_run)
    agent = CodexAgent(tmp_path, model_name="openai/test")
    asyncio.run(agent.run(MARKER + "Pick {object}", Environment(), SimpleNamespace()))
    assert calls == ["Pick the green bottle."]
    assert agent.name() == "codex"


def prepared_inventory(family, path):
    """A prepared rosbridge inventory naming each curated task's native task."""
    entries = [{"id": task["id"], "robot": task["robot"], "native_task": task["id"].split("/", 1)[1]}
               for task, _ in catalog(family.task_source(), family.configuration())]
    write_json(path / "tasks.json", entries)
    return path


def deployment(path, backend, runtime=RUNTIME_SCHEMA):
    write_json(path, {"schema": "rosbridge/deployment/1", "benchmark_runtime": runtime, "backend": backend,
                      "image": "sha256:" + "a" * 64, "legacy_tree_required": False, "mounts": []})
    return path


@pytest.mark.parametrize("name", ["task01", "task02", "task03", "task04", "task05"])
@pytest.mark.parametrize("runtime_schema", [None, "rlebench/task-harness/5", "rlebench/task-harness/7",
                                           "rlebench/task-harness/9"])
def test_incompatible_images_are_rejected_before_generation(tmp_path, name, runtime_schema):
    family = load(ROOT, name)
    config = family.configuration()
    output = tmp_path / "generated"
    with pytest.raises(ValueError, match="rerun rlebench prepare"):
        family.generate(config, family.task_source(), prepared_inventory(family, tmp_path),
                        deployment(tmp_path / "deployment.json", config.backend, runtime_schema), output,
                        agent_image="sha256:" + "b" * 64)
    assert not output.exists()


def test_schema_10_only_supports_the_default_rig(tmp_path):
    from dataclasses import replace

    family = load(ROOT, "task04")
    config = family.configuration()
    inventory = prepared_inventory(family, tmp_path)
    image = deployment(tmp_path / "deployment.json", config.backend, "rlebench/task-harness/10")
    selected = {"identifiers": ["robodojo/stack-bowls"], "agent_image": "sha256:" + "b" * 64}
    move = replace(config, environment={**config.environment, "configuration": "move"})
    with pytest.raises(ValueError, match="rerun rlebench prepare"):
        family.generate(move, family.task_source(), inventory, image, tmp_path / "tasks", **selected)
    tasks = family.generate(config, family.task_source(), inventory, image, tmp_path / "tasks", **selected)
    assert len(tasks) == 1


def owner_record(spec, *, success=False):
    native, maximum = spec["native_task"], spec["max_steps"]
    steps = 2 if success else maximum
    outcome = {"task": native, "seed": spec["seed"], "step": steps, "max_steps": maximum,
               "time_s": steps * .04, "success": success, "reward": float(success), "done": True,
               "reason": "success" if success else "max_steps"}
    initial = {"task": native, "seed": spec["seed"], "max_steps": maximum, "period_s": .04,
               "metadata": {"initialization": {"requested_seed": spec["seed"], "effective_layout": 7,
                                               "layout_ids": [7]}}}
    record = {"valid": True, "seed": spec["seed"], "session": "run", "provider": "rosbridge",
              "initialization": initial, "terminal": {"id": "run", "episodes": [outcome]}}
    return record, outcome


def verifier_inputs(tmp_path, *, success=False, episodes=1):
    family = load(ROOT, "task04")
    task = catalog(family.task_source(), family.configuration())[0][0]
    spec = {"task": task, "native_task": task["id"].split("/", 1)[1], "seed": 0,
            "max_steps": family.configuration().max_steps(task["id"]), "provider": "rosbridge"}
    record, outcome = owner_record(spec, success=success)
    root = tmp_path / "owner"
    evidence = root / "private/episode_01/evidence"
    evidence.mkdir(parents=True)
    (evidence / "episode-results.jsonl").write_text(json.dumps(outcome) + "\n")
    config = tmp_path / "protocol.json"
    return record, spec, root, evidence, config


@pytest.mark.parametrize("valid", [True, False])
@pytest.mark.parametrize("usage_complete", [None, True, False])
@pytest.mark.parametrize("mode", ["recording", "disabled", "missing"])
def test_verifier_keeps_spectator_status_separate_from_native_evidence(
        tmp_path, monkeypatch, valid, usage_complete, mode):
    from rlebench2.task_harness import verifier

    record, spec, root, evidence, config = verifier_inputs(tmp_path)
    if not valid:
        record["seed"] += 1
    if mode == "recording":
        directory = evidence / "recording"
        directory.mkdir()
        write_json(directory / "recording.json", {"schema": "rosbridge/recording/1", "views": {}})
    output = tmp_path / "verifier"
    write_json(config, {"episodes": 2, "episode_specs": [spec, spec], "recording": mode != "disabled"})
    argv = ["verify", "1", "--root", str(root), "--out", str(output), "--config", str(config)]
    if usage_complete is not None:
        argv.extend(["--require-complete-usage", "--usage-pause-file", str(tmp_path / "pause.json")])
        values = {"response_ids_complete": True, "audit_complete": usage_complete,
                  "input_tokens": 10, "output_tokens": 2,
                  "cached_input_tokens": 0, "reasoning_output_tokens": 0,
                  "cache_write_input_tokens": 0, "fresh_input_tokens": 10}
        monkeypatch.setattr(verifier, "load_usage", lambda _: values)
    monkeypatch.setattr("sys.argv", argv)
    monkeypatch.setattr(verifier, "stop_agent_processes", lambda: None)
    monkeypatch.setattr(verifier, "snapshot", lambda *args: None)
    operations = []

    def command(root, operation, episode):
        operations.append(operation)
        return record
    monkeypatch.setattr(verifier, "owner_command", command)
    passed = valid and usage_complete is not False
    assert verifier.main() == (0 if passed else 1)
    assert ("advance" in operations) is passed
    episode = read_json(output / "episode.json")
    assert episode["valid"] is valid
    if valid:
        assert (episode["reason"], episode["steps"]) == ("step_limit", spec["max_steps"])
    if usage_complete is False:
        assert read_json(output / "reward.json")["valid"] == 0
        assert (tmp_path / "pause.json").is_file()
    recording = read_json(output / "artifacts.json")["recording"]
    if mode == "disabled":
        assert recording == {"enabled": False}
    else:
        assert recording["enabled"] and recording["complete"] is False


@pytest.mark.parametrize("failure", ["archive", "timeout"])
@pytest.mark.parametrize("independent", [False, True])
def test_artifact_failure_preserves_saved_native_verdict(tmp_path, monkeypatch, failure, independent):
    import signal
    import tarfile
    import time

    from rlebench2 import recording
    from rlebench2.task_harness import verifier

    record, spec, root, evidence, config = verifier_inputs(tmp_path, success=True)
    output = tmp_path / "output"
    write_json(config, {"episodes": 1, "episode_specs": [spec], "recording": True,
                       **({"version": "independent-evaluation-v1", "memory_retention": "reset"}
                          if independent else {})})
    monkeypatch.setattr(sys, "argv", ["verify", "1", "--root", str(root), "--out", str(output),
                                      "--config", str(config)])
    monkeypatch.setattr(verifier, "stop_agent_processes", lambda: None)
    monkeypatch.setattr(verifier, "snapshot", lambda *args: None)
    monkeypatch.setattr(verifier, "owner_command", lambda *args: record)
    monkeypatch.setattr(recording, "recording_status", lambda *args, **kwargs: {"complete": True})

    def add(*args, **kwargs):
        if failure == "timeout":
            time.sleep(10)
        raise OSError("Archive storage unavailable")
    monkeypatch.setattr(tarfile.TarFile, "add", add)

    def export(evidence, destination, **kwargs):
        assert read_json(output / "episode.json")["success"] is True
        assert read_json(output / "reward.json") == {"reward": 1.0, "valid": 1.0}
        return recording.export_evidence(evidence, destination, timeout=0.05, **kwargs)
    monkeypatch.setattr(verifier, "export_evidence", export)
    handler = signal.getsignal(signal.SIGALRM)
    assert verifier.main() == 0
    assert read_json(output / "episode.json")["valid"] is True
    if independent:
        episode = read_json(output / "episode.json")
        assert episode["task_id"] == spec["task"]["id"] and episode["seed"] == spec["seed"]
        assert episode["protocol"] == "independent-evaluation-v1"
    assert read_json(output / "reward.json") == {"reward": 1.0, "valid": 1.0}
    artifacts = read_json(output / "artifacts.json")
    assert not artifacts["evidence"]["complete"]
    assert ("TimeoutError" if failure == "timeout" else "OSError") in artifacts["evidence"]["error"]
    assert not (output / "evidence.tar.gz").exists()
    assert (output / "evidence.tar.gz.partial").exists()
    assert signal.getsignal(signal.SIGALRM) == handler
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


@pytest.mark.parametrize("seeds,selection", [
    (None, "all"),
    ([2, 7], ["robocasa/close-blender-lid", "robocasa/close-fridge"]),
])
def test_generation_uses_real_harbor_loader_and_separates_private_inputs(
        family, tmp_path, monkeypatch, seeds, selection):
    from rlebench2.runner import job_config

    # This test covers generated task isolation and Harbor serialization;
    # request-policy capability is exercised in test_providers.py.
    monkeypatch.setattr("rlebench2.runner.configure_request_policy",
                        lambda agent, options, **kwargs: options)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    benchmark = family.configuration()
    if seeds is not None:
        settings = benchmark.as_dict()
        settings["selection"] = selection
        settings["protocol"].update(episodes=len(seeds), seeds=seeds)
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.safe_dump(settings))
        benchmark = family.configuration(config_path)
    out = tmp_path / "generated"
    generated_tasks = family.generate(
        benchmark, family.task_source(), prepared_inventory(family, tmp_path),
        deployment(tmp_path / "deployment.json", "robocasa"), out, agent_image="sha256:" + "b" * 64)
    assert len(generated_tasks) == (len(load_catalog(family.task_source()))
                                    if selection == "all" else len(selection)) * benchmark.protocol.episodes
    assert generated_tasks[0]["id"] == f"robocasa/close-blender-lid-seed-{benchmark.protocol.seeds[0]}"
    for entry in generated_tasks:
        generated = out / entry["path"]
        private = generated / "environment/sim"
        assert {path.name for path in private.iterdir()} == {"coordinator.json"}
        assert family.validate_task(generated).config.task.version == benchmark.version
        protocol = read_json(generated / "tests/protocol.json")
        owner = read_json(private / "coordinator.json")
        assert protocol["episode_specs"] == owner["episodes"]
        assert owner["runtime_root"] == "/opt/rosbridge" and owner["provider"] == "rosbridge"
        base_id, seed = entry["id"].rsplit("-seed-", 1)
        limit = benchmark.protocol.task_step_limits[base_id]
        assert len(owner["episodes"]) == protocol["episodes"] == 1
        assert protocol["seeds"] == [int(seed)]
        for index, spec in enumerate(owner["episodes"], 1):
            assert spec["max_steps"] == limit and spec["seed"] == int(seed)
            prompt = (generated / f"steps/episode_{index:02d}/instruction.md").read_text()
            assert f"{limit} native control steps" in prompt
    task = out / generated_tasks[0]["path"]
    assert task.name == f"01-close-blender-lid-seed-{benchmark.protocol.seeds[0]}"
    for index in range(1, 2):
        step = task / f"steps/episode_{index:02d}"
        prompt = (step / "instruction.md").read_text()
        assert prompt == (step / "workdir/instruction.md").read_text()
        assert prompt.startswith("<!-- rlebench:resolved-episode-instruction -->")
        assert "${" not in prompt and "previous-result" not in prompt
        assert "Solve the task efficiently using the running rosbridge environment." in prompt
        assert "independent evaluation episode" in prompt
        assert "fresh workspace and conversation" in prompt
        assert ".kinex/devices/" in prompt and "harness.md" in prompt
        assert not any(secret in prompt for secret in ("seed", "layout_ids", "native_task"))
        setup = (step / "workdir/setup.sh").read_text()
        assert "python -m rlebench2.workspace\n" in setup and "--agent" not in setup
    loaded = family.validate_task(task)
    assert len(loaded.config.steps) == 1
    assert not loaded.config.artifacts
    assert loaded.config.agent.user == "agent"
    assert loaded.config.verifier.user == "root" and loaded.config.verifier.timeout_sec == 1800
    assert all(step.verifier.timeout_sec == 1800 and step.verifier.user == "root"
               for step in loaded.config.steps)
    assert loaded.config.environment.docker_image == "sha256:" + "b" * 64
    compose = yaml.safe_load((task / "environment/docker-compose.yaml").read_text())
    assert set(compose["services"]) == {"main", "sim"}
    assert compose["services"]["sim"]["command"][0] == "/opt/bootstrap/bin/python"
    assert compose["services"]["main"]["volumes"] == ["state:/run/rlebench",
        "./workspace-ownership.json:/etc/rlebench/generated-workspace.json:ro"]
    assert compose["services"]["main"]["image"] == loaded.config.environment.docker_image
    assert not (task / "environment/Dockerfile").exists()
    assert "rlebench2.task_harness.verifier" in (task / "tests/verify.py").read_text()
    config, env, _ = job_config(out, agent="claude-code", model="provider/test",
                                gpu="2", jobs=tmp_path / "jobs", name="test")
    assert config["tasks"][0]["path"] == str(task)
    assert config["agents"][0]["import_path"] == "rlebench2.agent_adapters.claude_code:ClaudeCodeAgent"
    assert env["RLEBENCH_GPU"] == "2"
    selected, _, _ = job_config(out, agent="claude-code", model="provider/test",
                                gpu="2", jobs=tmp_path / "jobs", name="selected",
                                identifiers=["robocasa/close-blender-lid"])
    assert [item["path"] for item in selected["tasks"]] == [
        str(out / f"01-close-blender-lid-seed-{seed}") for seed in benchmark.protocol.seeds]
    with pytest.raises(ValueError, match="Selected task IDs"):
        job_config(out, agent="claude-code", model="provider/test",
                   gpu="2", jobs=tmp_path / "jobs", name="missing", identifiers=["missing"])
    job, _, _ = job_config(out, agent="kinex", model="openai/test",
                           gpu="2", jobs=tmp_path / "jobs", name="test")
    assert job["tasks"] == config["tasks"]
    with pytest.raises(ValueError, match="Output exists"):
        family.generate(family.configuration(), "unused", "unused", "unused", out,
                        agent_image="sha256:" + "b" * 64)


@pytest.mark.parametrize("change", [
    {"seeds": [0, 0, 0]}, {"seeds": []}, {"task_step_limits": {"missing": 300}},
    {"task_seeds": {"missing": [5]}},
    {"task_seeds": {"robodojo/make-toast": 5}},
    {"task_seeds": {"robodojo/make-toast": [-1]}},
    {"task_seeds": {"robodojo/make-toast": [True]}},
    {"task_seeds": {"robodojo/make-toast": [0, 1]}},
    {"instruction_bindings": {"missing": {"target": "target"}}},
    {"instruction_bindings": {}},
])
def test_invalid_native_selectors_fail_before_effects(tmp_path, change):
    family = load(ROOT, "task04")
    data = family.configuration().as_dict()
    data["protocol"].update(change)
    path = tmp_path / "protocol.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        family.configuration(path)


@pytest.mark.parametrize("value", ["false", 0, {}, None])
def test_recording_switch_requires_boolean(tmp_path, family, value):
    data = family.configuration().as_dict()
    data["environment"]["recording"] = value
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError, match="environment.recording must be a boolean"):
        family.configuration(path)


@pytest.mark.parametrize("name", ["task01", "task02", "task03", "task04", "task05"])
def test_protocol_rejects_ambiguous_budget_and_seed_sequences(name, tmp_path):
    family = load(ROOT, name)
    data = family.configuration().as_dict()
    for change in ({"episodes": 0}, {"seeds": [0, 1]}, {"episodes": 2, "seeds": [0, 0]},
                   {"safety_timeout_sec": float("nan")}):
        path = tmp_path / "config.yaml"
        altered = {**data, "protocol": {**data["protocol"], **change}}
        path.write_text(yaml.safe_dump(altered))
        with pytest.raises(ValueError):
            family.configuration(path)


@pytest.mark.parametrize("change", [{"memory_retention": "retain"}, {"previous_episode_feedback": True},
                                    {"instruction_source": "unknown"},
                                    {"instruction_overrides": ["robocasa/close-fridge"]}])
def test_independent_native_protocol_rejects_conflicting_policies(family, tmp_path, change):
    data = family.configuration().as_dict()
    data["protocol"].update(change)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        family.configuration(path)


def test_independent_robocasa_requires_explicit_scene(family, tmp_path):
    data = family.configuration().as_dict()
    del data["environment"]["scene"]
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError, match="explicit scene split"):
        family.configuration(path)
