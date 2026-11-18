"""Generated rosbridge task structure, instruction privacy and verifier evidence contracts."""

import json
import sys
from pathlib import Path

import pytest
import yaml

from rlebench2.family_loader import load
from rlebench2.io import read_json, write_json
from rlebench2.task_harness import RUNTIME_SCHEMA
from rlebench2.task_harness.catalog import catalog

ROOT = Path(__file__).resolve().parents[1]
FAMILIES = ("task01", "task02", "task03")




def test_plus_native_language_is_opaque_but_scene_bindings_remain_strict():
    from rlebench2.task_harness.instructions import MARKER, resolve_instruction

    text = "Use the {{surface}}.\nThen follow <this> hint."
    task = {"id": "robotwin-plus/place-shoe-aloha-agilex-language-plus",
            "instruction": "{instruction}", "backend_kwargs": {"task_config": "demo_language_plus"}}
    spec = {"task": task, "instruction_template": {"policy": "original_native",
            "bindings": {"instruction": "instruction"}, "prompt": MARKER + "{instruction}"}}
    public = {"task": {"id": task["id"], "context": {"instruction": text}}}
    assert resolve_instruction(spec, public)["instruction"] == text
    task["backend_kwargs"]["task_config"] = "demo_clean"
    with pytest.raises(ValueError, match="binding"):
        resolve_instruction(spec, public)


def test_instruction_variant_changes_only_declared_catalog_goals():
    from dataclasses import replace

    from rlebench2.task_harness.catalog import catalog

    family = load(ROOT, "task03")
    benchmark = family.configuration()
    original = catalog(family.task_source(), benchmark)
    task_id = original[0][0]["id"]
    protocol = replace(benchmark.protocol, instruction_overrides=(task_id,),
                       instruction_templates={task_id: "Lift the block."},
                       instruction_bindings={k: v for k, v in benchmark.protocol.instruction_bindings.items()
                                             if k != task_id})
    changed = catalog(family.task_source(), replace(benchmark, protocol=protocol))
    assert changed[0][0] == {**original[0][0], "instruction": "Lift the block."}
    assert changed[1:] == original[1:]
    with pytest.raises(ValueError, match="instruction_overrides"):
        replace(benchmark.protocol, instruction_templates={task_id: "Lift the block."})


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



def deployment(tmp_path, backend="robotwin", runtime=RUNTIME_SCHEMA):
    path = tmp_path / "deployment.json"
    write_json(path, {"schema": "rosbridge/deployment/1", "backend": backend, "benchmark_runtime": runtime,
                      "image": "sha256:" + "a" * 64, "legacy_tree_required": False, "mounts": []})
    return path


@pytest.mark.parametrize("seeds,selection", [
    (None, "all"),
    ([2, 7], ["robotwin/handover-block-aloha-agilex", "robotwin/lift-pot-aloha-agilex"]),
])
@pytest.mark.parametrize("recording", [None, False, True])
def test_generated_tasks_use_harbor_steps_and_keep_owner_inputs_private(
        family, tmp_path, monkeypatch, seeds, selection, recording):
    from rlebench2.runner import job_config

    monkeypatch.setattr("rlebench2.runner.configure_request_policy",
                        lambda agent, options, **kwargs: options)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    benchmark = family.configuration()
    if seeds is not None or recording is not None:
        settings = benchmark.as_dict()
        if seeds is not None:
            settings["selection"] = selection
            settings["protocol"].update(episodes=len(seeds), seeds=seeds)
            settings["protocol"].pop("task_seeds")
        if recording is not None:
            settings["environment"]["recording"] = recording
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.safe_dump(settings))
        benchmark = family.configuration(config_path)
    out = tmp_path / "generated"
    generated = family.generate(benchmark, family.task_source(), tmp_path / "catalog", deployment(tmp_path),
                                out, agent_image="sha256:" + "b" * 64)
    assert [entry["id"] for entry in generated] == [
        task["id"] for task, _ in catalog(family.task_source(), benchmark)]
    assert generated[0]["id"] == "robotwin/handover-block-aloha-agilex"
    for entry in generated:
        task = out / entry["path"]
        loaded = family.validate_task(task)
        assert loaded.config.task.version == benchmark.version
        assert len(loaded.config.steps) == benchmark.protocol.episodes
        assert loaded.config.agent.user == "agent" and not loaded.config.artifacts
        assert loaded.config.agent.timeout_sec == benchmark.protocol.safety_timeout_sec
        assert all(step.verifier.timeout_sec == loaded.config.verifier.timeout_sec == 1800
                   and step.verifier.user == "root" for step in loaded.config.steps)
        protocol = read_json(task / "tests/protocol.json")
        private = task / "environment/sim"
        owner = read_json(private / "coordinator.json")
        assert protocol["episode_specs"] == owner["episodes"]
        assert protocol["recording"] is owner["recording"] is (recording is not False)
        assert protocol["realtime"] is False and protocol["provider"] == owner["provider"] == "rosbridge"
        assert protocol["memory_retention"] == "retain" and protocol["previous_episode_feedback"] is False
        assert owner["runtime_root"] == "/opt/rosbridge" and not (private / "catalog").exists()
        limit = benchmark.protocol.task_step_limits[entry["id"]]
        expected_seeds = list(seeds or benchmark.protocol.task_seeds.get(entry["id"], benchmark.protocol.seeds))
        assert protocol["seeds"] == expected_seeds
        prompts = []
        for index, spec in enumerate(owner["episodes"], 1):
            episode = yaml.safe_load((private / f"episode_{index:02d}.yaml").read_text())
            assert episode == spec["task"] and spec["seed"] == episode["seed"] == expected_seeds[index - 1]
            assert episode["backend_kwargs"]["max_steps"] == spec["max_steps"] == limit
            assert episode["execution_mode"] == "stepped" and episode["stop_on_success"] is True
            assert not {"realtime", "recording"} & set(episode["backend_kwargs"])
            step = task / f"steps/episode_{index:02d}"
            prompt = (step / "instruction.md").read_text()
            assert prompt == (step / "workdir/instruction.md").read_text()
            assert prompt.startswith("<!-- rlebench:resolved-episode-instruction -->")
            assert episode["instruction"] in prompt and "${" not in prompt
            assert f"{limit} native action frames" in prompt
            assert f"{benchmark.protocol.safety_timeout_sec} seconds" in prompt
            assert not any(name in prompt for name in ("roboenv", "ROBOENV", "TASK.md", "AGENTS.md"))
            setup = (step / "workdir/setup.sh").read_text()
            assert "python -m rlebench2.workspace\n" in setup and "kinex" not in setup
            prompts.append(prompt)
        assert len(set(prompts)) == 1
        compose = yaml.safe_load((task / "environment/docker-compose.yaml").read_text())
        assert set(compose["services"]) == {"main", "sim"}
        assert compose["services"]["main"]["image"] == loaded.config.environment.docker_image
        assert compose["services"]["main"]["volumes"] == ["state:/run/rlebench"]
        assert "build" not in compose["services"]["main"]
        assert "task_harness.coordinator" in " ".join(compose["services"]["sim"]["command"])
        assert compose["services"]["sim"]["healthcheck"]["interval"] == "5s"
        assert compose["services"]["sim"]["healthcheck"]["retries"] == 180
        assert not (task / "environment/Dockerfile").exists()
        assert "rlebench2.task_harness.verifier" in (task / "tests/verify.py").read_text()
    first = out / generated[0]["path"]
    config, env, _ = job_config(out, agent="claude-code", model="provider/test",
                                gpu="2", jobs=tmp_path / "jobs", name="test")
    assert config["tasks"][0]["path"] == str(first) and env["RLEBENCH_GPU"] == "2"
    assert config["agents"][0]["import_path"] == "rlebench2.agent_adapters.claude_code:ClaudeCodeAgent"
    selected, _, _ = job_config(out, agent="claude-code", model="provider/test", gpu="2",
                                jobs=tmp_path / "jobs", name="selected", identifiers=[generated[0]["id"]])
    assert [item["path"] for item in selected["tasks"]] == [str(first)]
    with pytest.raises(ValueError, match="Selected task IDs"):
        job_config(out, agent="claude-code", model="provider/test",
                   gpu="2", jobs=tmp_path / "jobs", name="missing", identifiers=["missing"])
    job, _, _ = job_config(out, agent="kinex", model="openai/test", gpu="2", jobs=tmp_path / "jobs", name="test")
    assert job["tasks"] == config["tasks"]
    with pytest.raises(ValueError, match="instruction templates require"):
        job_config(out, agent="example.agent:CustomAgent", model="provider/test",
                   gpu="2", jobs=tmp_path / "jobs", name="test")
    with pytest.raises(ValueError, match="Output exists"):
        family.generate(family.configuration(), "unused", "unused", "unused", out,
                        agent_image="sha256:" + "b" * 64)


@pytest.mark.parametrize("name", FAMILIES)
@pytest.mark.parametrize("runtime_schema", [None, "rlebench/native-tasks/2", "rlebench/task-harness/4",
                                            "rlebench/task-harness/5"])
def test_incompatible_images_are_rejected_before_generation(tmp_path, name, runtime_schema):
    family = load(ROOT, name)
    config = family.configuration()
    output = tmp_path / "generated"
    with pytest.raises(ValueError, match="rerun rlebench prepare"):
        family.generate(config, family.task_source(), "unused", deployment(tmp_path, config.backend, runtime_schema),
                        output, agent_image="sha256:" + "b" * 64)
    assert not output.exists()


@pytest.mark.parametrize("change", [
    {"seeds": [0, 0, 0]}, {"seeds": []}, {"task_step_limits": {"missing": 300}},
    {"task_seeds": {"missing": [5]}},
    {"task_seeds": {"robotwin/lift-pot-aloha-agilex": 5}},
    {"task_seeds": {"robotwin/lift-pot-aloha-agilex": [-1]}},
    {"task_seeds": {"robotwin/lift-pot-aloha-agilex": [True]}},
    {"task_seeds": {"robotwin/lift-pot-aloha-agilex": [0, 1]}},
    {"instruction_bindings": {"missing": {"target": "target"}}},
    {"instruction_bindings": {"robotwin/lift-pot-aloha-agilex": {}}},
])
def test_invalid_selectors_fail_before_effects(tmp_path, family, change):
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


@pytest.mark.parametrize("name", FAMILIES)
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


def owner_episode(tmp_path, family, *, success=False):
    """A rosbridge owner record and the retained evidence a finished episode leaves for the verifier."""
    benchmark = family.configuration()
    task = catalog(family.task_source(), benchmark)[0][0]
    limit = benchmark.protocol.task_step_limits[task["id"]]
    steps = 120 if success else limit
    spec = {"task": benchmark.episode(task, 0), "seed": 0, "max_steps": limit, "provider": "rosbridge"}
    outcome = {"episode": 0, "task": task["backend_kwargs"]["task_name"], "seed": 0, "step": steps,
               "max_steps": limit, "time_s": steps * .04, "success": success, "reward": float(success),
               "done": True, "reason": "success" if success else "timeout"}
    initial = {"episode": 0, "task": outcome["task"], "seed": 0, "max_steps": limit, "period_s": .04,
               "metadata": {"task_config": task["backend_kwargs"]["task_config"], "initialization": {}}}
    record = {"valid": True, "seed": 0, "session": "native", "initialization": initial,
              "terminal": {"id": "native", "episodes": [outcome]}}
    root = tmp_path / "owner"
    evidence = root / "private/episode_01/evidence"
    evidence.mkdir(parents=True)
    (evidence / "episode-results.jsonl").write_text(json.dumps(outcome) + "\n")
    return root, record, spec


@pytest.mark.parametrize("valid", [True, False])
@pytest.mark.parametrize("usage_complete", [None, True, False])
@pytest.mark.parametrize("mode", ["recording", "disabled", "missing"])
def test_verifier_keeps_spectator_status_separate_from_native_evidence(
        tmp_path, monkeypatch, family, valid, usage_complete, mode):
    from rlebench2.task_harness import ros_recording, verifier

    root, record, spec = owner_episode(tmp_path, family)
    if not valid:
        record["seed"] += 1
    if mode == "recording":
        (root / "private/episode_01/evidence/recording").mkdir()
        monkeypatch.setattr(ros_recording, "recording_status",
                            lambda *_, **__: {"complete": True, "video_available": True})
    config, output = tmp_path / "protocol.json", tmp_path / "verifier"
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
    assert read_json(output / "episode.json")["valid"] is valid
    if usage_complete is False:
        assert read_json(output / "reward.json")["valid"] == 0
        assert (tmp_path / "pause.json").is_file()
    recording = read_json(output / "artifacts.json")["recording"]
    if mode == "disabled":
        assert recording == {"enabled": False}
    else:
        assert recording["enabled"]
        assert recording["complete"] is (mode == "recording")
        assert recording["video_available"] is (mode == "recording")


@pytest.mark.parametrize("failure", ["archive", "timeout"])
def test_artifact_failure_preserves_saved_native_verdict(tmp_path, monkeypatch, family, failure):
    import signal
    import tarfile
    import time

    from rlebench2 import recording
    from rlebench2.task_harness import verifier

    root, record, spec = owner_episode(tmp_path, family, success=True)
    output, config = tmp_path / "output", tmp_path / "protocol.json"
    write_json(config, {"episodes": 1, "episode_specs": [spec], "recording": True})
    monkeypatch.setattr(sys, "argv", ["verify", "1", "--root", str(root), "--out", str(output),
                                      "--config", str(config)])
    monkeypatch.setattr(verifier, "stop_agent_processes", lambda: None)
    monkeypatch.setattr(verifier, "snapshot", lambda *args: None)
    monkeypatch.setattr(verifier, "owner_command", lambda *args: record)
    monkeypatch.setattr(recording, "recording_status", lambda *_, **__: {"complete": True})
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
    assert read_json(output / "reward.json") == {"reward": 1.0, "valid": 1.0}
    artifacts = read_json(output / "artifacts.json")
    assert not artifacts["evidence"]["complete"]
    assert ("TimeoutError" if failure == "timeout" else "OSError") in artifacts["evidence"]["error"]
    assert not (output / "evidence.tar.gz").exists()
    assert (output / "evidence.tar.gz.partial").exists()
    assert signal.getsignal(signal.SIGALRM) == handler
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)
