"""kinex-sim family generation, privacy and authoritative episode evidence contracts."""

import json
import sys
from pathlib import Path
from string import Template

import pytest
import yaml

from kinex_eval.family_loader import load
from kinex_eval.io import read_json, write_json
from kinex_eval.task_harness import RUNTIME_SCHEMA
from kinex_eval.task_harness.catalog import catalog, load_catalog
from kinex_eval.task_harness.generation import ANNOUNCED_STOP, FINAL_RESPONSE
from kinex_eval.task_harness.instructions import MARKER

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("policy", ["original_native", "modified"])
@pytest.mark.parametrize("object_name", ["red bottle", "blue cup"])
def test_catalog_goal_is_bound_before_model_call_without_native_appendix(policy, object_name):
    from kinex_eval.task_harness.instructions import MARKER, resolve_instruction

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
    # RoboTwin 2.0-Plus keeps upstream's stray braces, but no native instruction states an unfilled placeholder.
    spec["instruction_template"]["policy"] = "native"
    original = public["task"]["id"]
    for task_id, stray in ((original, False), ("robotwin-plus/stack-bowls-two", True)):
        spec["task"]["id"] = public["task"]["id"] = task_id
        for text, allowed in (("Stack the first bowl} on the second.", stray), ("Use the cushioning {{surface}}.", stray),
                              ("Stack {A} on the second bowl.", False)):
            public["task"]["native_instruction"] = text
            if allowed:
                assert resolve_instruction(spec, public)["prompt"] == text
            else:
                with pytest.raises(ValueError, match="unresolved"):
                    resolve_instruction(spec, public)
    spec["task"]["id"] = original
    public["task"]["id"] = "robodojo/other"
    with pytest.raises(ValueError, match="different task"):
        resolve_instruction(spec, public)


@pytest.mark.parametrize("bindings,goal,described,expected", [
    ({}, "Stack the blocks.", {"instruction": "stack blocks"}, "Stack the blocks."),
    ({"side": "target_side"}, "Turn the bottle to the {side}.",
     {"instruction": "native", "context": {"target_side": "left"}}, "Turn the bottle to the left."),
    ({"target": "target"}, "Lift the {target}.", {"instruction": "Lift the red cup."}, "Lift the red cup."),
])
def test_catalog_goals_resolve_from_what_kinex_sim_describes(bindings, goal, described, expected):
    from kinex_eval.task_harness.instructions import MARKER, resolve_instruction
    from kinex_eval.task_harness.sim_runtime import public_task

    spec = {"task": {"id": "robotwin/example", "instruction": goal},
            "instruction_template": {"policy": "modified", "bindings": bindings, "prompt": MARKER + goal}}
    assert resolve_instruction(spec, {"task": public_task(spec, described)})["instruction"] == expected
    if "context" in described:
        with pytest.raises(ValueError, match="no scene context"):
            resolve_instruction(spec, {"task": public_task(spec, {"instruction": "native"})})


def test_a_launch_selected_episode_needs_the_runs_instructions(monkeypatch):
    from kinex_eval.task_harness.sim_runtime import episode_spec

    spec = {"seed": 0, "instruction_templates": {"catalog": {"policy": "modified"}, "native": {"policy": "native"}}}
    monkeypatch.delenv("KINEX_EVAL_INSTRUCTIONS", raising=False)
    with pytest.raises(ValueError, match="--instructions catalog or native"):
        episode_spec(spec)
    monkeypatch.setenv("KINEX_EVAL_INSTRUCTIONS", "other")
    with pytest.raises(ValueError, match="--instructions"):
        episode_spec(spec)
    monkeypatch.setenv("KINEX_EVAL_INSTRUCTIONS", "native")
    chosen = episode_spec(spec)
    assert chosen["instruction_template"] == {"policy": "native"} and chosen["instructions"] == "native"
    fixed = {"seed": 0, "instruction_template": {"policy": "native"}}
    assert episode_spec(fixed) is fixed


@pytest.mark.parametrize("bad", ["", "Complete the benchmark task: play Xylophone.",
                                "Pick up the <target>.", "Put {object} in the bowl."])
def test_unresolved_or_placeholder_goals_cannot_reach_a_model(bad):
    from kinex_eval.task_harness.instructions import MARKER, resolve_instruction

    spec = {"task": {"id": "robotwin/example", "instruction": bad},
            "instruction_template": {"policy": "original_native", "bindings": {},
                                     "prompt": MARKER + bad}}
    public = {"task": {"id": "robotwin/example", "native_instruction": "", "context": {}}}
    with pytest.raises(ValueError):
        resolve_instruction(spec, public)


@pytest.mark.parametrize("policy", ["original_native", "modified"])
@pytest.mark.parametrize("native", [None, "", "Do a different task.", "Pick <target>."])
def test_static_catalog_goal_does_not_depend_on_native_language(policy, native):
    from kinex_eval.task_harness.instructions import MARKER, resolve_instruction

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
    from kinex_eval.task_harness.instructions import MARKER, resolve_instruction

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
    from kinex_eval.task_harness.instructions import validate_bindings

    with pytest.raises(ValueError):
        validate_bindings(goal, bindings)


@pytest.mark.parametrize("side,color", [("left", "green"), ("right", "blue")])
def test_episode_goal_resolves_public_sample_without_private_state(side, color):
    from kinex_eval.task_harness.instructions import MARKER, resolve_instruction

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
    from kinex_eval.task_harness.instructions import MARKER, resolve_instruction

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

    from kinex_eval.agent_adapters.instructions import MARKER, agent_instruction, template_digest

    class Environment:
        calls = 0
        template = MARKER + "Pick {object}"
        record = {"prompt_template_sha256": template_digest(template), "prompt": "Pick the blue bottle"}

        async def exec(self, *args, **kwargs):
            self.calls += 1
            return SimpleNamespace(return_code=0, stdout=json.dumps(self.record))

    env = Environment()
    original = "Native task goal.\nUse exactly the existing workflow.\n"
    assert asyncio.run(agent_instruction(original, env)) == original
    assert env.calls == 0
    assert asyncio.run(agent_instruction(env.template, env)) == "Pick the blue bottle"
    env.record["prompt"] = "Pick the red cup"
    assert asyncio.run(agent_instruction(env.template, env)) == "Pick the red cup"
    with pytest.raises(ValueError, match="different task"):
        asyncio.run(agent_instruction(MARKER + "A different task", env))


def prepared_inventory(family, path):
    """A prepared kinex-sim inventory naming each curated task's native task and its catalog step limit."""
    entries = [{"id": task["id"], "native_task": task["id"].split("/", 1)[1],
                "max_steps": 600}
               for task, _ in catalog(family.task_source(), family.configuration())]
    write_json(path / "tasks.json", entries)
    return path


def deployment(path, backend, runtime=RUNTIME_SCHEMA):
    write_json(path, {"schema": "kinex-sim/deployment/1", "benchmark_runtime": runtime, "backend": backend,
                      "image": "sha256:" + "a" * 64})
    return path


@pytest.mark.parametrize("name", ["task01", "task02", "task03", "task05"])
@pytest.mark.parametrize("runtime_schema", [None, "kinex-eval/task-harness/5", "kinex-eval/task-harness/7",
                                           "kinex-eval/task-harness/9", "kinex-eval/task-harness/10", "kinex-eval/task-harness/12"])
def test_incompatible_images_are_rejected_before_generation(tmp_path, name, runtime_schema):
    family = load(ROOT, name)
    config = family.configuration()
    output = tmp_path / "generated"
    with pytest.raises(ValueError, match="rerun kinex-eval prepare"):
        family.generate(config, family.task_source(), prepared_inventory(family, tmp_path),
                        deployment(tmp_path / "deployment.json", config.backend, runtime_schema), output,
                        agent_image="sha256:" + "b" * 64)
    assert not output.exists()


def test_task01_runs_v10_episodes_in_the_pretraining_kitchens(family, tmp_path):
    """v10 runs task01's held episodes in the pretraining kitchens, as a manifest configuration or a run's
    --sim-config."""
    from kinex_eval.task_harness import sim_options
    from kinex_eval.task_harness.sim_runtime import launch_options

    value = family.configuration().as_dict()
    value["environment"]["configuration"] = "v10"
    benchmark = family.configuration().from_dict(value, "robocasa")
    inventory = prepared_inventory(family, tmp_path)
    path = deployment(tmp_path / "deployment.json", "robocasa")
    out = tmp_path / "tasks"
    generated = family.generate(benchmark, family.task_source(), inventory, path, out,
                                agent_image="sha256:" + "b" * 64, identifiers=["robocasa/weigh-ingredients"])
    assert len(generated) == 50
    for entry in generated:
        spec, = read_json(out / entry["path"] / "tests/protocol.json")["episode_specs"]
        assert (spec["configuration"], spec["hold_to_step_limit"], spec["scene"]) == ("v10", True, {"split": "pretrain"})
        assert launch_options(spec)["configuration"] == "v10"
    basic = {key: value for key, value in spec.items() if key != "configuration"}
    ran = sim_options.apply(basic, {"config": "v10"})
    assert {key: value for key, value in ran.items() if key != "launch"} == spec


def test_a_family_can_announce_the_stepped_clock_and_the_stop_on_success(family, tmp_path):
    value = family.configuration().as_dict()
    value["environment"]["announce_stop_on_success"] = True
    with pytest.raises(ValueError, match="announce_stop_on_success"):
        family.configuration().from_dict(value, "robocasa")
    del value["environment"]["hold_to_step_limit"]
    benchmark = family.configuration().from_dict(value, "robocasa")
    out = tmp_path / "tasks"
    generated = family.generate(benchmark, family.task_source(), prepared_inventory(family, tmp_path),
                                deployment(tmp_path / "deployment.json", "robocasa"), out,
                                agent_image="sha256:" + "b" * 64, identifiers=["robocasa/close-fridge"])
    text = (out / generated[0]["path"] / "steps/episode_01/instruction.md").read_text()
    assert ANNOUNCED_STOP in text and FINAL_RESPONSE[False] not in text
    value["environment"]["announce_stop_on_success"] = "yes"
    with pytest.raises(ValueError, match="announce_stop_on_success"):
        family.configuration().from_dict(value, "robocasa")


def test_an_episode_that_is_not_held_ends_with_its_agent(family, tmp_path):
    value = family.configuration().as_dict()
    del value["environment"]["hold_to_step_limit"]
    benchmark = family.configuration().from_dict(value, "robocasa")
    out = tmp_path / "tasks"
    generated = family.generate(benchmark, family.task_source(), prepared_inventory(family, tmp_path),
                                deployment(tmp_path / "deployment.json", "robocasa"), out,
                                agent_image="sha256:" + "b" * 64, identifiers=["robocasa/close-fridge"])
    task = out / generated[0]["path"]
    assert FINAL_RESPONSE[False] in (task / "steps/episode_01/instruction.md").read_text()
    assert "hold_to_step_limit" not in read_json(task / "tests/protocol.json")["episode_specs"][0]
    assert family.validate_task(task).config.verifier.timeout_sec == 1800


def test_a_closed_book_familys_agent_reaches_its_model_alone(family, tmp_path):
    import yaml

    value = family.configuration().as_dict()
    value["environment"]["closed_book"] = "yes"
    with pytest.raises(ValueError, match="closed_book"):
        family.configuration().from_dict(value, "robocasa")
    out, composes = tmp_path / "tasks", {}
    for closed in (False, True):
        value["environment"]["closed_book"] = closed
        benchmark = family.configuration().from_dict(value, "robocasa")
        generated = family.generate(benchmark, family.task_source(), prepared_inventory(family, tmp_path),
                                    deployment(tmp_path / "deployment.json", "robocasa"), out / str(closed),
                                    agent_image="sha256:" + "b" * 64, identifiers=["robocasa/close-fridge"])
        task = out / str(closed) / generated[0]["path"]
        composes[closed] = yaml.safe_load((task / "environment/docker-compose.yaml").read_text())
        assert read_json(task / "tests/protocol.json").get("closed_book", False) is closed
    assert set(composes[False]["services"]) == {"main", "sim"} and "networks" not in composes[False]
    assert "HTTPS_PROXY" not in composes[False]["services"]["main"]["environment"]
    services = composes[True]["services"]
    # The episode's network has no way out but the proxy, whose hosts each run names.
    assert composes[True]["networks"] == {"default": {"internal": True},
                                          "egress": {"external": True, "name": "kinex-eval-egress"}}
    assert services["egress"]["networks"] == ["default", "egress"] and services["egress"]["image"] == "sha256:" + "b" * 64
    assert services["egress"]["command"][-1] == "kinex_eval.task_harness.egress"
    assert services["egress"]["environment"]["KINEX_EVAL_EGRESS_HOSTS"].startswith("${KINEX_EVAL_EGRESS_HOSTS:?")
    assert all("networks" not in services[name] for name in ("main", "sim"))
    assert services["main"]["depends_on"]["egress"] == {"condition": "service_healthy"}
    assert "healthcheck" in services["egress"]
    environment = services["main"]["environment"]
    assert environment["KINEX_EVAL_CLOSED_BOOK"] == "1"
    assert environment["HTTPS_PROXY"] == environment["HTTP_PROXY"] == "http://egress:3128"


def owner_record(spec, *, success=False):
    """A LIBERO episode's owner evidence: kinex-sim's description and its terminal record."""
    native, maximum = spec["native_task"], spec["max_steps"]
    steps = 2 if success else maximum
    outcome = {"task": native, "seed": spec["seed"], "step": steps,
               "time_s": steps * .05, "success": success, "reward": float(success), "done": True,
               "reason": "success" if success else "timeout"}
    description = {"task": native, "seed": spec["seed"], "instruction": "Do it.", "episode": {
        "execution_mode": "stepped", "period_s": .05, "max_steps": maximum, "early_stop": True,
        "configuration": None, "scene": {}, "task_id": spec["task"]["id"],
        "initialization": {"init_state_index": 0, "initialization_frames": 5}}}
    record = {"valid": True, "seed": spec["seed"], "session": "run", "provider": "kinex-sim",
              "description": description, "terminal": {"id": "run", "episodes": [outcome]}}
    return record, outcome


def verifier_inputs(tmp_path, *, success=False, episodes=1):
    family = load(ROOT, "task02")
    task = catalog(family.task_source(), family.configuration())[0][0]
    spec = {"task": task, "native_task": task["id"].split("/", 1)[1], "seed": 0,
            "max_steps": 600, "provider": "kinex-sim"}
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
    from kinex_eval.task_harness import verifier

    record, spec, root, evidence, config = verifier_inputs(tmp_path)
    if not valid:
        record["seed"] += 1
    if mode == "recording":
        directory = evidence / "recording"
        directory.mkdir()
        write_json(directory / "recording.json", {"schema": "kinex-sim/recording/1", "views": {}})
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
    monkeypatch.setattr(verifier, "snapshot", lambda *args, **kwargs: None)
    operations = []

    def command(root, operation, episode, timeout=1200):
        assert timeout == 1200  # an episode that is not held finishes at once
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

    from kinex_eval import recording
    from kinex_eval.task_harness import verifier

    record, spec, root, evidence, config = verifier_inputs(tmp_path, success=True)
    output = tmp_path / "output"
    write_json(config, {"episodes": 1, "episode_specs": [spec], "recording": True,
                       **({"version": "independent-evaluation-v1", "memory_retention": "reset"}
                          if independent else {})})
    monkeypatch.setattr(sys, "argv", ["verify", "1", "--root", str(root), "--out", str(output),
                                      "--config", str(config)])
    monkeypatch.setattr(verifier, "stop_agent_processes", lambda: None)
    monkeypatch.setattr(verifier, "snapshot", lambda *args, **kwargs: None)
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
    from kinex_eval.runner import job_config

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
    limits = {entry["id"]: entry["max_steps"] for entry in read_json(tmp_path / "tasks.json")}
    for entry in generated_tasks:
        generated = out / entry["path"]
        private = generated / "environment/sim"
        assert {path.name for path in private.iterdir()} == {"coordinator.json"}
        assert family.validate_task(generated).config.task.version == benchmark.version
        protocol = read_json(generated / "tests/protocol.json")
        owner = read_json(private / "coordinator.json")
        assert protocol["episode_specs"] == owner["episodes"]
        assert owner["runtime_root"] == "/opt/kinex-sim" and owner["provider"] == "kinex-sim"
        base_id, seed = entry["id"].rsplit("-seed-", 1)
        limit = limits[base_id]
        assert len(owner["episodes"]) == protocol["episodes"] == 1
        assert protocol["seeds"] == [int(seed)]
        for index, spec in enumerate(owner["episodes"], 1):
            assert spec["max_steps"] == limit and spec["seed"] == int(seed)
            assert spec["instruction_template"]["self_contained"]
            assert "configuration" not in spec
    task = out / generated_tasks[0]["path"]
    assert task.name == f"01-close-blender-lid-seed-{benchmark.protocol.seeds[0]}"
    for index in range(1, 2):
        step = task / f"steps/episode_{index:02d}"
        prompt = (step / "instruction.md").read_text()
        assert prompt == (step / "workdir/instruction.md").read_text()
        assert prompt.startswith("<!-- kinex-eval:resolved-episode-instruction -->")
        assert "${" not in prompt and "previous-result" not in prompt
        template = Template((ROOT / "src/kinex_eval/task_harness/templates/episode-instruction.md").read_text())
        assert prompt == MARKER + template.substitute(goal="Close the blender lid.", final_response=FINAL_RESPONSE[True])
        assert "harness.md" not in prompt and "joint_target" not in prompt and "depth" not in prompt
        assert not any(secret in prompt for secret in ("seed", "layout_ids", "native_task"))
        setup = (step / "workdir/setup.sh").read_text()
        assert "python -m kinex_eval.workspace\n" in setup and "--agent" not in setup
    loaded = family.validate_task(task)
    assert len(loaded.config.steps) == 1
    assert not loaded.config.artifacts
    assert loaded.config.agent.user == "agent"
    # task01 holds an episode its agent leaves to the step limit, in the verifier's budget.
    assert loaded.config.verifier.user == "root" and loaded.config.verifier.timeout_sec == 3600
    assert all(step.verifier.timeout_sec == 3600 and step.verifier.user == "root"
               for step in loaded.config.steps)
    assert loaded.config.environment.docker_image == "sha256:" + "b" * 64
    compose = yaml.safe_load((task / "environment/docker-compose.yaml").read_text())
    assert set(compose["services"]) == {"main", "sim"}
    assert compose["services"]["sim"]["command"][0] == "/opt/bootstrap/bin/python"
    assert compose["services"]["main"]["volumes"] == ["state:/run/kinex-eval",
        "./workspace-ownership.json:/etc/kinex-eval/generated-workspace.json:ro"]
    assert compose["services"]["main"]["image"] == loaded.config.environment.docker_image
    assert not (task / "environment/Dockerfile").exists()
    assert "kinex_eval.task_harness.verifier" in (task / "tests/verify.py").read_text()
    config, env, _ = job_config(out, model="openai/test", gpu="2", jobs=tmp_path / "jobs", name="test")
    assert config["tasks"][0]["path"] == str(task)
    assert config["agents"][0]["import_path"] == "kinex_eval.agent_adapters.kinex.adapter:KinexAgent"
    assert env["KINEX_EVAL_GPU"] == "2"
    selected, _, _ = job_config(out, model="openai/test", gpu="2", jobs=tmp_path / "jobs", name="selected",
                                identifiers=["robocasa/close-blender-lid"])
    assert [item["path"] for item in selected["tasks"]] == [
        str(out / f"01-close-blender-lid-seed-{seed}") for seed in benchmark.protocol.seeds]
    with pytest.raises(ValueError, match="Selected task IDs"):
        job_config(out, model="openai/test", gpu="2", jobs=tmp_path / "jobs", name="missing",
                   identifiers=["missing"])
    with pytest.raises(ValueError, match="Output exists"):
        family.generate(family.configuration(), "unused", "unused", "unused", out,
                        agent_image="sha256:" + "b" * 64)


@pytest.mark.parametrize("change", [
    # Step limits are kinex-sim's catalog's; a manifest may not state its own.
    {"seeds": [0, 0, 0]}, {"seeds": []}, {"task_step_limits": {"robotwin/handover-block-aloha-agilex": 300}},
    {"task_seeds": {"missing": [5]}},
    {"task_seeds": {"robotwin/handover-block-aloha-agilex": 5}},
    {"task_seeds": {"robotwin/handover-block-aloha-agilex": [-1]}},
    {"task_seeds": {"robotwin/handover-block-aloha-agilex": [True]}},
    {"task_seeds": {"robotwin/handover-block-aloha-agilex": [0, 1]}},
    {"instruction_bindings": {"missing": {"target": "target"}}},
    {"instruction_bindings": {}},
])
def test_invalid_native_selectors_fail_before_effects(tmp_path, change):
    family = load(ROOT, "task03")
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


@pytest.mark.parametrize("name", ["task01", "task02", "task03", "task05"])
def test_protocol_rejects_ambiguous_budget_and_seed_sequences(name, tmp_path):
    family = load(ROOT, name)
    data = family.configuration().as_dict()
    for change in ({"episodes": 0}, {"seeds": [*data["protocol"]["seeds"], 99]}, {"episodes": 2, "seeds": [0, 0]},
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
