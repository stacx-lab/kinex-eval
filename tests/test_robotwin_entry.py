"""Unified selection preserves native identity, budgets and isolated preparation."""

import json
from pathlib import Path

import pytest
import yaml

from rlebench2 import cli, family_loader
from rlebench2.io import read_json, write_json
from rlebench2.robotwin import PLUS_CONFIGS, resolve
from rlebench2.task_harness import RUNTIME_SCHEMA
from rlebench2.task_harness.catalog import catalog
from rlebench2.task_harness.generation import generate
from rlebench2.task_harness.instructions import resolve_instruction
from rlebench2.task_harness.ros_runtime import launch_options

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("suite,count,family_name", [
    ("easy", 50, "task01"), ("hard", 50, "task02"), ("plus", 400, "task03")])
@pytest.mark.parametrize("instructions", ["native", "rle"])
def test_presets_preserve_scene_identity_and_budget(suite, count, family_name, instructions):
    choice = resolve(ROOT, suite=suite, instructions=instructions)
    family = family_loader.load(ROOT, choice.family)
    baseline = family.configuration()
    tasks = catalog(family.task_source(), choice.benchmark)
    assert choice.family == family_name and len(tasks) == count
    assert choice.benchmark.environment == baseline.environment
    assert choice.benchmark.protocol.seeds == baseline.protocol.seeds
    assert choice.benchmark.protocol.task_seeds == baseline.protocol.task_seeds
    assert choice.benchmark.protocol.task_step_limits == baseline.protocol.task_step_limits
    assert choice.benchmark.protocol.episodes == baseline.protocol.episodes
    assert {task["id"] for task, _ in tasks} == {
        task["id"] for task, _ in catalog(family.task_source(), baseline)}
    for task, _ in tasks:
        bindings = choice.benchmark.protocol.instruction_bindings.get(task["id"], {})
        if instructions == "native":
            assert task["instruction"] == "{instruction}"
            assert bindings == {"instruction": "instruction"}
            assert task["id"] not in choice.benchmark.protocol.instruction_overrides
        else:
            assert task["instruction"] != "{instruction}"


def test_plus_filter_is_order_independent_and_cannot_be_bypassed_by_ids():
    configs = ["demo_language_plus", "demo_camera"]
    first = resolve(ROOT, suite="plus", plus_config=configs)
    second = resolve(ROOT, suite="plus", plus_config=list(reversed(configs)))
    assert first == second
    family = family_loader.load(ROOT, first.family)
    tasks = catalog(family.task_source(), first.benchmark)
    assert len(tasks) == 100
    assert {task["backend_kwargs"]["task_config"] for task, _ in tasks} == set(configs)
    clean = next(task["id"] for task, _ in catalog(family.task_source(), family.configuration())
                 if task["backend_kwargs"]["task_config"] == "demo_clean")
    with pytest.raises(ValueError, match="--ids"):
        resolve(ROOT, suite="plus", plus_config=configs, identifiers=[clean])


@pytest.mark.parametrize("options", [
    {"provider": "robobridge"}, {"provider": "roboenv"},
    {"plus_config": ["demo_clean"]},
    {"suite": "plus", "plus_config": ["all", "demo_clean"]},
    {"suite": "plus", "plus_config": ["demo_camera", "demo_camera"]},
    {"suite": "plus", "plus_config": ["typo"]}, {"variant": "../other"},
])
def test_invalid_combinations_fail_before_preparation(options):
    with pytest.raises(ValueError):
        resolve(ROOT, **options)


def test_custom_config_keeps_its_protocol_and_has_a_separate_namespace(tmp_path):
    baseline = resolve(ROOT, suite="hard")
    config = baseline.benchmark.as_dict()
    config["version"] = "custom-budget-v1"
    config["protocol"]["safety_timeout_sec"] = 1200
    path = tmp_path / "benchmark.yaml"
    path.write_text(yaml.safe_dump(config))
    choice = resolve(ROOT, suite="hard", config=path)
    assert choice.benchmark.as_dict() == config
    assert choice.artifact_family != baseline.artifact_family
    with pytest.raises(ValueError, match="owns its instruction"):
        resolve(ROOT, suite="hard", config=path, instructions="rle")


@pytest.mark.parametrize("command", ["prepare-sim", "prepare"])
def test_cli_passes_resolved_protocol_to_existing_builders(monkeypatch, command):
    from rlebench2 import prepare

    calls = []
    def capture(*args, **kwargs):
        calls.append((args, kwargs))
        return {"ready": True}
    monkeypatch.setattr(prepare, "prepare_simulator" if command == "prepare-sim" else "prepare", capture)
    args = cli.parser().parse_args(["--repo", str(ROOT), command, "robotwin", "--suite", "plus",
                                   "--instructions", "rle", "--plus-config", "demo_language_plus"])
    assert cli.execute(args) == {"ready": True}
    positional, keyword = calls[0]
    choice = args.robotwin_selection
    assert positional[1].DIRECTORY.name == "task03"
    assert positional[2] == ROOT / "../rosbridge"
    assert "provider" not in keyword and keyword["config"] == choice.benchmark
    assert choice.benchmark.provider == "rosbridge"
    assert len(choice.benchmark.selection) == 50
    if command == "prepare":
        assert keyword["variant"] == choice.variant


@pytest.mark.parametrize("instructions", ["native", "rle"])
def test_generated_hard_preset_runs_through_kinex_and_binds_public_language(tmp_path, monkeypatch, instructions):
    from rlebench2 import artifacts

    monkeypatch.setenv("OPENAI_API_KEY", "dry-run-fixture")
    choice = resolve(ROOT, suite="hard", instructions=instructions)
    family = family_loader.load(ROOT, choice.family)
    task, source = catalog(family.task_source(), choice.benchmark)[0]
    deployment = tmp_path / "deployment.json"
    write_json(deployment, {"schema": "rosbridge/deployment/1", "backend": "robotwin",
                           "image": "sha256:" + "1" * 64, "legacy_tree_required": False,
                           "mounts": [], "benchmark_runtime": RUNTIME_SCHEMA})
    output = tmp_path / "generated" / choice.artifact_family
    generate(choice.benchmark, family.task_source(), tmp_path, deployment, output,
             identifiers=[task["id"]], agent_image="sha256:" + "2" * 64)
    spec = read_json(output / source.parent.name / "tests/protocol.json")["episode_specs"][0]
    options = launch_options(spec)
    assert bool(options.get("native_instruction")) == (instructions == "native")
    native = "Pick the native object {label}.\nThen place it on the pad."
    resolved = resolve_instruction(spec, {"task": {"id": task["id"],
        "native_instruction": native, "context": {"instruction": native}}})
    assert resolved["instruction"] == (native if instructions == "native" else task["instruction"])
    assert resolved["policy"] == ("original_native" if instructions == "native" else "modified")
    # Resolve authored family files from ROOT, and generated artifacts from this test's root.
    original = family_loader.load
    monkeypatch.setattr(family_loader, "repository", lambda path=None: tmp_path)
    monkeypatch.setattr(family_loader, "load", lambda root, name: original(ROOT, name))
    args = cli.parser().parse_args(["run", "robotwin", "--suite", "hard", "--instructions", instructions,
                                   "-a", "kinex", "-m", "openai/test", "--dry-run"])
    preview = cli.execute(args)
    assert preview["job"]["agents"][0]["import_path"].endswith(":KinexAgent")
    assert [task["path"] for task in preview["job"]["tasks"]] == [str(output / source.parent.name)]
    assert preview["job"]["retry"]["max_retries"] == 0
    calls = []
    monkeypatch.setattr(artifacts, "clean", lambda root, owner, **kwargs: calls.append((owner, kwargs)) or {})
    cli.execute(cli.parser().parse_args(["clean", "robotwin", "--suite", "hard",
                                        "--instructions", instructions, "--dry-run"]))
    assert calls == [(choice.artifact_family, {"dry_run": True})]


def test_cli_rejects_selection_options_on_legacy_entries_and_wrong_regeneration(tmp_path, capsys):
    assert cli.main(["--repo", str(ROOT), "list", "task01", "--suite", "hard"]) == 1
    assert "require the robotwin entry" in capsys.readouterr().err
    wrong = tmp_path / "prepared.json"
    write_json(wrong, {"artifact_family": "task01-rosbridge", "benchmark_config": {}})
    assert cli.main(["--repo", str(ROOT), "generate", "robotwin", "--prepared", str(wrong)]) == 1
    assert "Prepared RoboTwin preset differs" in capsys.readouterr().err
    assert cli.main(["--repo", str(ROOT), "list", "robotwin", "--suite", "plus",
                     "--instructions", "native"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert len(output["tasks"]) == 400
    assert set(output["robotwin"]["configurations"]) == set(PLUS_CONFIGS)
