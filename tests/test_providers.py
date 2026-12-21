"""Endpoint recipes must reach Kinex without exposing credentials."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from harbor.utils.env import resolve_env_vars

from kinex_eval import runner
from kinex_eval.agent_adapters.request_policy import request_policy
from kinex_eval.cli import main, parser
from kinex_eval.providers import AGENT, ENDPOINTS, egress_hosts, resolve


@pytest.mark.parametrize("endpoint,credential,provider", [
    ("openai/api", "OPENAI_API_KEY", "openai"),
    ("anthropic/api", "ANTHROPIC_API_KEY", "anthropic"),
    ("kimi/api", "MOONSHOT_API_KEY", "moonshotai"),
    ("kimi/api-cn", "MOONSHOT_API_KEY", "moonshotai-cn"),
])
def test_builtin_endpoint_matrix(endpoint, credential, provider):
    result = resolve("vendor/model", endpoint, environ={credential: "1"})
    assert result.endpoint == endpoint and result.model == provider + "/model"
    assert "${" + credential + "}" in result.env.values()


def test_subscription_endpoint_uses_the_native_login():
    result = resolve("openai/model", "openai/codex", environ={"OPENAI_API_KEY": "unused", "KINEX_DATA_DIR": "/d"})
    assert result.model == "openai-codex/model" and result.kwargs == {"subscription": True}
    assert result.env == {"KINEX_DATA_DIR": "/d"}
    assert result.unsets == ["OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE"]
    assert resolve("openai-codex/model", environ={}).endpoint == "openai/codex"


def test_kinex_runs_any_other_pi_provider_with_its_own_key():
    result = resolve("deepseek/deepseek-flash", environ={"DEEPSEEK_API_KEY": "secret"})
    assert (result.model, result.endpoint) == ("deepseek/deepseek-flash", None)
    assert result.env == {"DEEPSEEK_API_KEY": "${DEEPSEEK_API_KEY}"}
    with pytest.raises(ValueError, match="Set OPENROUTER_API_KEY"):
        resolve("openrouter/vendor/model", environ={})
    with pytest.raises(ValueError, match="provider/model"):
        resolve("served-model", environ={})


def test_custom_urls_model_aliases_and_providers():
    openai = resolve("served-model", "openai/api", environ={
        "OPENAI_API_KEY": "secret", "OPENAI_API_BASE": "http://localhost:8000/v1"})
    assert openai.env["OPENAI_BASE_URL"] == "http://localhost:8000/v1" and openai.model == "openai/served-model"
    anthropic = resolve("served-model", "anthropic/api", environ={
        "ANTHROPIC_API_KEY": "secret", "ANTHROPIC_BASE_URL": "https://gateway.example/anthropic"})
    assert anthropic.env["ANTHROPIC_BASE_URL"] == "https://gateway.example/anthropic"
    assert resolve("kimi/model", "kimi/api-cn", environ={"MOONSHOT_API_KEY": "secret"}).model == "moonshotai-cn/model"
    with pytest.raises(ValueError, match="provider/model"):
        resolve("served-model", "openai/api", environ={"OPENAI_API_KEY": "secret"})


@pytest.mark.parametrize("url", ["file:///tmp/key", "https://key@host/v1", "https://host:bad/v1",
                                 "https://host/v1?token=secret", "https://host/v1#fragment"])
def test_invalid_base_urls_are_rejected_without_echoing_secrets(url):
    with pytest.raises(ValueError, match="API base URL") as error:
        resolve("openai/test", environ={"OPENAI_API_KEY": "private", "OPENAI_BASE_URL": url})
    assert url not in str(error.value)


def test_unknown_endpoints_and_missing_keys():
    with pytest.raises(ValueError, match="Unsupported endpoint"):
        resolve("openai/test", "xai/api", environ={})
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        resolve("openai/test", environ={})
    with pytest.raises(ValueError, match="required"):
        resolve(None, environ={})
    assert ENDPOINTS == ("openai/api", "openai/codex", "anthropic/api", "kimi/api", "kimi/api-cn")


@pytest.fixture
def tasks(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    root = tmp_path / "tasks"
    for index in range(4):
        directory = root / f"0{index + 1}-task"
        directory.mkdir(parents=True)
        (directory / "task.toml").write_text(f'[metadata]\ntask_id = "task/{index}"\n')
    return root


def options(tmp_path, **changes):
    return {"model": "openai/test", "gpu": "0", "jobs": tmp_path / "jobs", "name": "test", **changes}


def test_endpoint_configuration_survives_harbor_serialization(tasks, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "anthropic-secret")
    config, variables, unsets = runner.job_config(tasks, **options(tmp_path, model="anthropic/test"))
    agent = config["agents"][0]
    assert agent["import_path"] == AGENT and agent["model_name"] == "anthropic/test"
    assert variables == {"KINEX_EVAL_GPU": "0"} and unsets == []
    assert "anthropic-secret" not in json.dumps(config)
    assert resolve_env_vars(agent["env"])["ANTHROPIC_API_KEY"] == "anthropic-secret"


def test_a_closed_book_run_names_its_endpoints_hosts_for_the_egress(tasks, tmp_path, monkeypatch):
    assert egress_hosts(resolve("openai/gpt", "openai/codex", environ={})) == ["chatgpt.com", "auth.openai.com"]
    assert egress_hosts(resolve("anthropic/test", environ={"ANTHROPIC_API_KEY": "k"})) == ["api.anthropic.com"]
    served = {"OPENAI_API_KEY": "k", "OPENAI_BASE_URL": "https://models.example:8443/v1"}
    assert egress_hosts(resolve("openai/test", environ=served)) == ["models.example:8443"]
    with pytest.raises(ValueError, match="HTTPS"):
        egress_hosts(resolve("openai/test", environ={**served, "OPENAI_BASE_URL": "http://10.0.0.2:8000/v1"}))
    with pytest.raises(ValueError, match="whose hosts"):
        egress_hosts(resolve("xai/grok", environ={"XAI_API_KEY": "k"}))
    # Only a job with a closed-book task carries the variable its proxy needs.
    assert "KINEX_EVAL_EGRESS_HOSTS" not in runner.job_config(tasks, **options(tmp_path))[1]
    (tasks / "01-task/tests").mkdir()
    (tasks / "01-task/tests/protocol.json").write_text(json.dumps({"closed_book": True}))
    variables = runner.job_config(tasks, **options(tmp_path))[1]
    assert variables["KINEX_EVAL_EGRESS_HOSTS"] == "api.openai.com"
    monkeypatch.setenv("XAI_API_KEY", "k")
    with pytest.raises(ValueError, match="whose hosts"):
        runner.job_config(tasks, **options(tmp_path, model="xai/grok"))
    made = []
    monkeypatch.setattr(runner, "egress_network", lambda: made.append(True))
    assert runner.run(tasks, dry_run=True, **options(tmp_path))["environment"]["KINEX_EVAL_EGRESS_HOSTS"]
    assert not made


@pytest.mark.parametrize("tier", ["default", "priority"])
def test_cli_model_options_override_local_config(tasks, tmp_path, capsys, tier):
    original = {"reasoning_effort": "high", "version": "fixture", "effort": "high", "service_tier": "priority"}
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(original))
    assert main(["run", str(tasks), "-m", "openai/test", "--agent-config", str(path),
                 "--reasoning-effort", "low", "--service-tier", tier, "--dry-run"]) == 0
    options = json.loads(capsys.readouterr().out)["job"]["agents"][0]["kwargs"]
    assert options["reasoning_effort"] == "low" and options["version"] == "fixture"
    assert options["service_tier"] == tier and "effort" not in options
    assert json.loads(path.read_text()) == original


def test_service_tier_requires_an_openai_endpoint(tasks, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with pytest.raises(ValueError, match="OpenAI endpoint"):
        runner.job_config(tasks, **options(tmp_path, model="anthropic/test", service_tier="default"))


def test_device_pool_and_overlapping_targets(tasks, tmp_path):
    result = runner.run([tasks, tasks / "01-task"], devices=["cuda:2", "cuda:5"],
                        dry_run=True, **options(tmp_path))
    runs = result["runs"]
    assert [r["environment"]["KINEX_EVAL_GPU"] for r in runs] == ["2", "5"]
    paths = [task["path"] for r in runs for task in r["job"]["tasks"]]
    assert len(paths) == len(set(paths)) == 4
    assert all(r["job"]["n_concurrent_trials"] == 1 for r in runs)
    assert len({r["job"]["job_name"] for r in runs}) == 2
    slotted = runner.run(tasks, devices=["cuda:2", "cuda:5"], concurrency=2, dry_run=True, **options(tmp_path))
    assert all(r["job"]["n_concurrent_trials"] == 2 for r in slotted["runs"])
    cpu = runner.run(tasks, devices=["cpu"], concurrency=3, dry_run=True, **options(tmp_path))
    assert cpu["job"]["n_concurrent_trials"] == 3


def test_cpu_selection_rejects_gpu_task_and_invalid_pools(tasks, tmp_path):
    environment = tasks / "01-task/environment"
    environment.mkdir()
    (environment / "docker-compose.yaml").write_text(
        "services:\n  sim:\n    deploy:\n      resources:\n        reservations:\n"
        "          devices:\n            - capabilities: [gpu]\n")
    with pytest.raises(ValueError, match="requires a GPU"):
        runner.run(tasks, devices=["cpu"], dry_run=True, **options(tmp_path))
    for devices in (["cuda:0", "cuda:0"], ["cpu", "cuda:0"], ["cuda:invalid"]):
        with pytest.raises(ValueError):
            runner.run(tasks, devices=devices, dry_run=True, **options(tmp_path))


def test_resolved_configuration_creates_real_harbor_adapter(tasks, tmp_path):
    from harbor.agents.factory import AgentFactory
    from harbor.models.trial.config import AgentConfig

    config, _, _ = runner.job_config(tasks, **options(tmp_path))
    installed = AgentFactory.create_agent_from_config(
        AgentConfig.model_validate(config["agents"][0]), logs_dir=tmp_path / "logs")
    assert type(installed).__name__ == "KinexAgent"
    assert installed.extra_env["OPENAI_API_KEY"] == "test-key"


def test_runtime_unsets_conflicting_auth_and_forwards_harbor_args(tasks, tmp_path, monkeypatch):
    seen = []

    def launch(command, *, env):
        config = json.loads(Path(command[command.index("-c") + 1]).read_text())
        assert "test-key" not in json.dumps(config)
        assert "OPENAI_API_KEY" not in env
        assert config["agents"][0]["kwargs"]["subscription"] is True
        assert command[-2:] == ["--ak", "reasoning_effort=medium"]
        seen.append(config)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(runner.subprocess, "run", launch)
    assert runner.run(tasks, extra=["--ak", "reasoning_effort=medium"],
                      **options(tmp_path, endpoint="openai/codex"))["returncode"] == 0
    assert len(seen) == 1
    assert __import__("os").environ["OPENAI_API_KEY"] == "test-key"


def test_cli_matches_reference_selectors_and_rejects_another_agent(tmp_path, capsys):
    args = parser().parse_args(["run", "task01/01-task", "task01/02-task",
        "-m", "kimi/model", "-e", "kimi/api", "--device", "cuda:0", "cuda:1",
        "-o", str(tmp_path), "--jobs", "2"])
    assert len(args.taskset) == 2 and args.endpoint == "kimi/api"
    assert args.device == ["cuda:0", "cuda:1"] and args.jobs_dir == tmp_path
    assert args.jobs == 2
    for argv in (["run", "task01", "-a", "kinex", "-m", "openai/test"],
                 ["run", "task01", "-m", "openai/test", "--", "-acodex"],
                 ["run", "task01", "-m", "openai/test", "--", "--agent=codex"],
                 ["run", "task01", "-m", "openai/test", "--", "--agent-import-path", "x:Y"]):
        with pytest.raises(SystemExit):
            main(argv)
    capsys.readouterr()


def test_dry_run_redacts_inline_harbor_credentials(tasks, tmp_path):
    preview = runner.run(tasks, dry_run=True, extra=["--ae", "CUSTOM_API_KEY=private-value"],
                         **options(tmp_path))
    assert "private-value" not in json.dumps(preview)
    assert preview["command"][-1] == "CUSTOM_API_KEY=<redacted>"


def test_request_policy_is_native_retries_with_reported_usage():
    assert request_policy() == {"max_request_retries": 50, "usage_accounting": "reported-responses"}
