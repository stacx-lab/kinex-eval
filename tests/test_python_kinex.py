"""Compatibility checks for the Python Kinex runtime and opt-in paired layouts."""

import json

import pytest

from kinex_eval.agent_adapters.image import node_version, stage_kinex
from kinex_eval.runner import job_config
from kinex_eval.task_harness.robodojo import SEEDED_PAIR, episode_plan


@pytest.mark.parametrize("assets", [
    ("src/kinex/__init__.py", "src/kinex/lib/calibration/__init__.py", "src/kinex_cli/data/ros/fixture.msg",
     "src/kinex_cli/pi/ui/render.ts", "src/kinex_cli/pi/session/settings.ts",
     "src/kinex_cli/hosts/standalone/bridge.py", "src/kinex_cli/setup/procedures/demo/SKILL.md",
     "src/kinex_cli/campaigns/policy/prompts/worker.txt"),
    ("packages/core/assets/python/kinex/__init__.py", "packages/setup/assets/lib/fixture.py"),
])
def test_python_snapshot_has_runtime_and_no_user_state(tmp_path, assets):
    src = tmp_path / "kinex"
    out = tmp_path / "context"
    for f in ("uv.lock", "VERSION", "README.md", ".env", "src/kinex_cli/cli.py", *assets):
        (src / f).parent.mkdir(parents=True, exist_ok=True)
        (src / f).write_text("fixture")
    pi = src / "src/kinex_cli/pi"
    pi.mkdir(exist_ok=True)
    (pi / "package.json").write_text(json.dumps({"engines": {"node": ">=22.21.0"}}))
    (pi / "node_modules").mkdir()
    (pi / "node_modules/local").touch()
    (src / "pyproject.toml").write_text('[project]\nversion = "1.3.0"')
    (src / ".kinex-eval-source.json").write_text(json.dumps({"revision": "fixture"}))
    stage_kinex(src, out, uv=src / "VERSION")
    installed = json.loads((out / "kinex/installation.json").read_text())
    assert installed["version"] == "1.3.0"
    assert node_version(out / "kinex") == "22.21.0"
    assert not (out / "kinex/src/kinex_cli/pi/node_modules").exists()
    assert (out / "kinex/src/kinex_cli/cli.py").is_file()
    assert all((out / "kinex" / f).is_file() for f in assets)
    assert not (out / "kinex/.env").exists()


def test_pi_subscription_and_unsupported_host(tmp_path):
    (tmp_path / "task.toml").write_text('[metadata]\ntask_id="fixture"')
    options = dict(model="openai/test", endpoint="openai/codex", gpu="0", jobs=tmp_path / "jobs", name="test")
    result, _, _ = job_config(tmp_path, **options)
    agent, = result["agents"]
    assert agent["model_name"] == "openai-codex/test" and agent["kwargs"]["subscription"]
    config = tmp_path / "agent.json"
    config.write_text(json.dumps({"host": "codex"}))
    with pytest.raises(ValueError, match="only supports Pi"):
        job_config(tmp_path, agent_config=config, **options)


def test_pair_explicit_and_deterministic():
    from types import SimpleNamespace

    task = {"id": "robodojo/make-toast"}
    meta = {"native_task": "make_toast", "dimension": "generalization"}
    config = SimpleNamespace(protocol=SimpleNamespace(version="robodojo-v1",
        evaluation={"layout_sampling": SEEDED_PAIR, "tasks": {task["id"]: meta}}))
    layouts = [{"layout_id": i, "layout_file": f"{i}.json", "layout_sha256": str(i)} for i in range(100)]
    inventory = {task["id"] + suffix: {"native_task": "make_toast" + suffix.replace("-", "_"),
                 "saved_layouts": layouts} for suffix in ("", "-random")}
    plan = episode_plan(config, task, inventory)
    assert [p["evaluation"]["variant"] for p in plan] == ["standard", "random"]
    assert plan == episode_plan(config, task, inventory)
    meta["dimension"] = "open"
    plan = episode_plan(config, task, inventory)
    assert len({p["seed"] for p in plan}) == 2
    assert all(p["evaluation"]["variant"] == "standard" for p in plan)
