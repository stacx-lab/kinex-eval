"""Endpoint recipes must reach the intended harness without exposing credentials."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from harbor.utils.env import resolve_env_vars

from rlebench2 import runner
from rlebench2.agent_adapters.request_policy import configure, request_policy
from rlebench2.cli import main, parser
from rlebench2.providers import COMPAT, resolve


@pytest.mark.parametrize("endpoint", COMPAT)
def test_claude_compatible_endpoints(endpoint):
    url, keys, target = COMPAT[endpoint]
    result = resolve("cc", endpoint.split("/")[0] + "/model", endpoint,
                     environ={keys[0]: "private-key"})
    assert result.agent == "claude-code" and result.model == "model"
    assert result.env[target] == "${" + keys[0] + "}"
    assert result.env["ANTHROPIC_BASE_URL"] == url
    assert "reasoning_effort" not in result.kwargs
    assert "CLAUDE_CODE_MAX_CONTEXT_TOKENS" not in result.env
    assert "CLAUDE_CODE_OAUTH_TOKEN" in result.unsets
    assert target not in result.unsets
    assert "private-key" not in repr(result)


@pytest.mark.parametrize("agent,endpoint,credential,expected", [
    ("cc", "anthropic/api", "ANTHROPIC_API_KEY", "claude-code"),
    ("cc", "anthropic/claude-code", "CLAUDE_CODE_OAUTH_TOKEN", "claude-code"),
    ("codex-cli", "openai/api", "OPENAI_API_KEY", "codex"),
    ("codex", "openai/codex", "CODEX_FORCE_AUTH_JSON", "codex"),
    ("agy", "gemini/api", "GEMINI_API_KEY", "antigravity-cli"),
    ("grok", "xai/api", "XAI_API_KEY", "rlebench2.agent_adapters.grok:GrokAgent"),
    ("grok", "xai/grok-build", "GROK_FORCE_AUTH_JSON", "rlebench2.agent_adapters.grok:SubscriptionGrokAgent"),
    ("kinex", "openai/api", "OPENAI_API_KEY", "rlebench2.agent_adapters.kinex.adapter:KinexAgent"),
    ("kinex", "anthropic/api", "ANTHROPIC_API_KEY", "rlebench2.agent_adapters.kinex.adapter:KinexAgent"),
    ("kinex", "kimi/api", "MOONSHOT_API_KEY", "rlebench2.agent_adapters.kinex.adapter:KinexAgent"),
    ("kinex", "kimi/api-cn", "MOONSHOT_API_KEY", "rlebench2.agent_adapters.kinex.adapter:KinexAgent"),
])
def test_builtin_endpoint_matrix(agent, endpoint, credential, expected):
    result = resolve(agent, "vendor/model", endpoint, environ={credential: "1"})
    assert result.agent == expected
    assert result.endpoint == endpoint
    if credential == "CODEX_FORCE_AUTH_JSON":
        assert result.host_env[credential] == "1"
        assert credential not in result.env
    else:
        assert "${" + credential + "}" in result.env.values()


def test_custom_urls_model_aliases_and_auth_isolation():
    codex = resolve("codex", "served-model", environ={
        "OPENAI_API_KEY": "secret", "OPENAI_API_BASE": "http://localhost:8000/v1",
        "CODEX_FORCE_AUTH_JSON": "1"})
    assert codex.env["OPENAI_BASE_URL"] == "http://localhost:8000/v1"
    assert "CODEX_FORCE_AUTH_JSON" in codex.unsets
    claude = resolve("cc", "served-model", environ={
        "ANTHROPIC_AUTH_TOKEN": "secret", "ANTHROPIC_BASE_URL": "https://gateway.example/anthropic"})
    assert claude.env["ANTHROPIC_AUTH_TOKEN"] == "${ANTHROPIC_AUTH_TOKEN}"
    assert "ANTHROPIC_API_KEY" not in claude.env
    assert resolve("agy", "gemini-test", environ={"GEMINI_API_KEY": "secret"}).model == "google/gemini-test"
    assert resolve("kinex", "kimi/model", "kimi/api-cn", environ={"MOONSHOT_API_KEY": "secret"}).model == "moonshotai-cn/model"


@pytest.mark.parametrize("url", ["file:///tmp/key", "https://key@host/v1", "https://host:bad/v1",
                                 "https://host/v1?token=secret", "https://host/v1#fragment"])
def test_invalid_base_urls_are_rejected_without_echoing_secrets(url):
    with pytest.raises(ValueError, match="API base URL") as error:
        resolve("codex", "openai/test", environ={"OPENAI_API_KEY": "private", "OPENAI_BASE_URL": url})
    assert url not in str(error.value)


def test_unknown_endpoints_missing_keys_and_oracle():
    with pytest.raises(ValueError, match="Unsupported endpoint"):
        resolve("codex", "openai/test", "kimi/api", environ={})
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        resolve("codex", "openai/test", environ={})
    with pytest.raises(ValueError, match="required"):
        resolve("kinex", environ={})
    assert resolve("oracle", environ={}).model is None
    with pytest.raises(ValueError, match="oracle takes no"):
        resolve("oracle", endpoint="openai/api", environ={})
    for agent in ("opencode", "gemini-cli", "example.agent:CustomAgent"):
        assert resolve(agent, "vendor/model", environ={}).agent == agent


@pytest.fixture
def tasks(tmp_path):
    root = tmp_path / "tasks"
    for index in range(4):
        directory = root / f"0{index + 1}-task"
        directory.mkdir(parents=True)
        (directory / "task.toml").write_text(f'[metadata]\ntask_id = "task/{index}"\n')
    return root


def options(tmp_path, **changes):
    return {"agent": "oracle", "model": None, "gpu": "0", "jobs": tmp_path / "jobs",
            "name": "test", **changes}


@pytest.fixture
def endpoint_only(monkeypatch):
    """Exercise endpoint serialization independently of native retry capability."""
    monkeypatch.setattr(runner, "configure_request_policy", lambda agent, options, **kw: options)


def test_endpoint_configuration_survives_harbor_serialization(tasks, tmp_path, monkeypatch, endpoint_only):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth-secret")
    config, variables, unsets = runner.job_config(tasks, **options(tmp_path,
        agent="cc", model="anthropic/test", endpoint="anthropic/claude-code"))
    assert variables["CLAUDE_FORCE_OAUTH"] == "1"
    assert "CLAUDE_FORCE_OAUTH" not in config["agents"][0]["env"]
    assert "oauth-secret" not in json.dumps(config)
    assert "ANTHROPIC_API_KEY" in unsets
    assert resolve_env_vars(config["agents"][0]["env"])["CLAUDE_CODE_OAUTH_TOKEN"] == "oauth-secret"


@pytest.mark.parametrize("agent", ["codex", "codex-cli", "kinex"])
@pytest.mark.parametrize("tier", ["default", "priority"])
def test_cli_model_options_override_local_config(tasks, tmp_path, monkeypatch, capsys, agent, tier):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    original = {"reasoning_effort": "high", "version": "fixture"}
    if agent == "kinex":
        original.update(effort="high", service_tier="priority")
    else:
        original["config"] = {"service_tier": "priority", "features": {
            "fast_mode": True, "shell_tool": True}}
    path = tmp_path / "agent.json"
    path.write_text(json.dumps(original))
    assert main(["run", str(tasks), "-a", agent, "-m", "openai/test",
                 "--agent-config", str(path), "--reasoning-effort", "low",
                 "--service-tier", tier, "--dry-run"]) == 0
    options = json.loads(capsys.readouterr().out)["job"]["agents"][0]["kwargs"]
    assert options["reasoning_effort"] == "low" and options["version"] == "fixture"
    if agent == "kinex":
        assert options["service_tier"] == tier and "effort" not in options
    else:
        assert options["config"]["service_tier"] == tier
        assert options["config"]["features"] == {
            "fast_mode": tier == "priority", "shell_tool": True}
        assert options["config"]["model_providers"]["rlebench-openai"]["stream_max_retries"] == 50
    assert json.loads(path.read_text()) == original


def test_service_tier_rejects_unsupported_agents_and_config(tasks, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    for agent in ("cc", "kinex"):
        with pytest.raises(ValueError, match="OpenAI endpoint"):
            runner.job_config(tasks, **options(tmp_path, agent=agent, model="anthropic/test",
                                              service_tier="default"))
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    path = tmp_path / "invalid.json"
    for config in ([], {"features": []}):
        path.write_text(json.dumps({"config": config}))
        with pytest.raises(ValueError, match="JSON objects"):
            runner.job_config(tasks, **options(tmp_path, agent="codex", model="openai/test",
                                              agent_config=path, service_tier="default"))


def test_device_pool_and_overlapping_targets(tasks, tmp_path):
    result = runner.run([tasks, tasks / "01-task"], devices=["cuda:2", "cuda:5"],
                        dry_run=True, **options(tmp_path))
    runs = result["runs"]
    assert [r["environment"]["RLEBENCH_GPU"] for r in runs] == ["2", "5"]
    paths = [task["path"] for r in runs for task in r["job"]["tasks"]]
    assert len(paths) == len(set(paths)) == 4
    assert all(r["job"]["n_concurrent_trials"] == 1 for r in runs)
    assert len({r["job"]["job_name"] for r in runs}) == 2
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


@pytest.mark.parametrize("agent,model,credential,class_name", [
    ("cc", "anthropic/test", "ANTHROPIC_API_KEY", "ClaudeCodeAgent"),
    ("codex", "openai/test", "OPENAI_API_KEY", "Codex"),
    ("agy", "google/test", "GEMINI_API_KEY", "AntigravityCli"),
    ("grok", "xai/test", "XAI_API_KEY", "GrokAgent"),
    ("kinex", "openai/test", "OPENAI_API_KEY", "KinexAgent"),
])
def test_resolved_configuration_creates_real_harbor_adapter(
    tasks, tmp_path, monkeypatch, agent, model, credential, class_name, endpoint_only,
):
    from harbor.agents.factory import AgentFactory
    from harbor.models.trial.config import AgentConfig

    monkeypatch.setenv(credential, "test-provider-key")
    config, _, _ = runner.job_config(tasks, **options(tmp_path, agent=agent, model=model))
    installed = AgentFactory.create_agent_from_config(
        AgentConfig.model_validate(config["agents"][0]), logs_dir=tmp_path / "logs")
    assert type(installed).__name__ == class_name
    assert installed.extra_env[credential] == "test-provider-key"


def test_runtime_unsets_conflicting_auth_and_forwards_harbor_args(tasks, tmp_path, monkeypatch, endpoint_only):
    monkeypatch.setenv("ZAI_API_KEY", "private-key")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "old-subscription")
    seen = []

    def launch(command, *, env):
        config = json.loads(Path(command[command.index("-c") + 1]).read_text())
        assert "private-key" not in json.dumps(config)
        assert "CLAUDE_CODE_OAUTH_TOKEN" not in env
        assert env["ZAI_API_KEY"] == "private-key"
        assert config["agents"][0]["env"]["ANTHROPIC_AUTH_TOKEN"] == "${ZAI_API_KEY}"
        assert command[-2:] == ["--ak", "reasoning_effort=medium"]
        seen.append(config)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(runner.subprocess, "run", launch)
    assert runner.run(tasks, extra=["--ak", "reasoning_effort=medium"],
                      **options(tmp_path, agent="cc", model="zai/model", endpoint="zai/api"))["returncode"] == 0
    assert len(seen) == 1
    assert "CLAUDE_CODE_OAUTH_TOKEN" in __import__("os").environ


def test_cli_matches_reference_selectors_and_rejects_duplicate_agent(tmp_path, capsys):
    args = parser().parse_args(["run", "task01/01-task", "task01/02-task", "-a", "cc",
        "-m", "kimi/model", "-e", "kimi/kimi-code", "--device", "cuda:0", "cuda:1",
        "-o", str(tmp_path), "--jobs", "2"])
    assert len(args.taskset) == 2 and args.endpoint == "kimi/kimi-code"
    assert args.device == ["cuda:0", "cuda:1"] and args.jobs_dir == tmp_path
    assert args.jobs == 2
    for argv in (["run", "task01", "-a", "cc", "-a", "codex"],
                 ["run", "task01", "-a", "cc", "--", "-acodex"],
                 ["run", "task01", "-a", "cc", "--", "--agent=codex"]):
        with pytest.raises(SystemExit):
            main(argv)
    capsys.readouterr()


def test_dry_run_redacts_inline_harbor_credentials(tasks, tmp_path):
    preview = runner.run(tasks, dry_run=True, extra=["--ae", "CUSTOM_API_KEY=private-value"],
                         **options(tmp_path))
    assert "private-value" not in json.dumps(preview)
    assert preview["command"][-1] == "CUSTOM_API_KEY=<redacted>"


@pytest.mark.parametrize("agent", ["acp:example", "opencode", "gemini-cli", "aider"])
def test_unverified_agents_cannot_silently_bypass_request_policy(tasks, tmp_path, agent):
    with pytest.raises(ValueError, match="no verified native request-policy adapter"):
        runner.job_config(tasks, **options(tmp_path, agent=agent, model="vendor/model"))


def test_grok_starts_fresh_sessions_and_subscription_requires_file(tmp_path):
    from rlebench2.agent_adapters.grok import GrokAgent, SubscriptionGrokAgent

    agent = GrokAgent(tmp_path / "logs", model_name="xai/test")
    first = agent._build_run_script("'first'")
    session = agent._session_id
    second = agent._build_run_script("'second'")
    assert agent._session_id != session
    assert f"--session-id {session}" in first
    assert f"--session-id {agent._session_id}" in second
    subscribed = SubscriptionGrokAgent(tmp_path / "logs", model_name="xai/test",
                                      extra_env={"GROK_AUTH_JSON_PATH": str(tmp_path / "missing")})
    with pytest.raises(ValueError, match="not found"):
        subscribed._auth_json_path()


def test_codex_auth_selector_does_not_corrupt_harbor_reports(tasks, tmp_path, monkeypatch):
    from harbor.agents.factory import AgentFactory
    from harbor.models.trial.config import AgentConfig
    from harbor.trial.trial import Trial

    auth = tmp_path / "auth.json"
    auth.write_text("{}")
    monkeypatch.setenv("CODEX_FORCE_AUTH_JSON", "1")
    monkeypatch.setenv("CODEX_AUTH_JSON_PATH", str(auth))
    config, variables, _ = runner.job_config(tasks, **options(
        tmp_path, agent="codex", model="openai/test", endpoint="openai/codex"))
    assert variables["CODEX_FORCE_AUTH_JSON"] == "1"
    installed = AgentFactory.create_agent_from_config(
        AgentConfig.model_validate(config["agents"][0]), logs_dir=tmp_path / "logs")
    assert installed._resolve_auth_json_path() == auth
    trial = SimpleNamespace()
    trial.agent = installed
    trial.user_agent = None
    trial.task = SimpleNamespace(config=SimpleNamespace(verifier=SimpleNamespace(env={})))
    trial.config = SimpleNamespace(verifier=SimpleNamespace(env={}))
    trial.paths = SimpleNamespace(trial_dir=tmp_path / "output")
    trial.paths.trial_dir.mkdir()
    report = trial.paths.trial_dir / "result.json"
    original = '{"episode": 1, "steps": 1949, "version": "0.155.0"}'
    report.write_text(original)
    Trial._scrub_jobs_dir(trial)
    assert report.read_text() == original


def test_claude_auth_selector_preserves_numbers_and_scrubs_the_actual_token(tasks, tmp_path, monkeypatch):
    from harbor.agents.factory import AgentFactory
    from harbor.models.trial.config import AgentConfig
    from harbor.trial.trial import Trial

    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "private-oauth-credential")
    config, variables, _ = runner.job_config(tasks, **options(tmp_path, agent="cc",
        model="anthropic/claude-opus-5-5", endpoint="anthropic/claude-code"))
    monkeypatch.setenv("CLAUDE_FORCE_OAUTH", variables["CLAUDE_FORCE_OAUTH"])
    installed = AgentFactory.create_agent_from_config(
        AgentConfig.model_validate(config["agents"][0]), logs_dir=tmp_path / "logs")
    assert installed._should_force_oauth()
    trial = SimpleNamespace(agent=installed, user_agent=None,
        task=SimpleNamespace(config=SimpleNamespace(verifier=SimpleNamespace(env={}))),
        config=SimpleNamespace(verifier=SimpleNamespace(env={})),
        paths=SimpleNamespace(trial_dir=tmp_path / "output"))
    trial.paths.trial_dir.mkdir()
    report = trial.paths.trial_dir / "result.json"
    record = {"episode": 1, "steps": 1949, "version": "2.1.296",
              "credential": "private-oauth-credential"}
    report.write_text(json.dumps(record))
    Trial._scrub_jobs_dir(trial)
    assert json.loads(report.read_text()) == {**record, "credential": "[REDACTED]"}


@pytest.mark.parametrize("endpoint", COMPAT)
def test_compatible_claude_effort_and_context_are_explicit_run_options(tasks, tmp_path, monkeypatch, endpoint, endpoint_only):
    _, keys, _ = COMPAT[endpoint]
    monkeypatch.setenv(keys[0], "offline")
    configuration = tmp_path / "agent.json"
    configuration.write_text(json.dumps({"reasoning_effort": "low",
                                        "extra_env": {"CLAUDE_CODE_MAX_CONTEXT_TOKENS": "64000"}}))
    config, _, _ = runner.job_config(tasks, **options(tmp_path, agent="cc", model="vendor/model",
        endpoint=endpoint, agent_config=configuration, reasoning_effort="medium"))
    agent = config["agents"][0]
    assert agent["kwargs"]["reasoning_effort"] == "medium"
    assert agent["env"]["CLAUDE_CODE_MAX_CONTEXT_TOKENS"] == "64000"
    assert "extra_env" not in agent["kwargs"]


def test_claude_request_policy_reaches_real_harbor_factory(tasks, tmp_path, monkeypatch):
    from harbor.agents.factory import AgentFactory
    from harbor.models.trial.config import AgentConfig

    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "offline-oauth")
    config, _, _ = runner.job_config(tasks, **options(tmp_path, agent="cc",
        model="anthropic/claude-opus-5-5", endpoint="anthropic/claude-code",
        reasoning_effort="high"))
    agent = AgentFactory.create_agent_from_config(
        AgentConfig.model_validate(config["agents"][0]), logs_dir=tmp_path / "logs")
    assert agent.extra_env["CLAUDE_CODE_MAX_RETRIES"] == "50"
    assert agent.extra_env["CLAUDE_CODE_RETRY_WATCHDOG"] == "1"
    assert agent.extra_env["CLAUDE_CODE_OAUTH_TOKEN"] == "offline-oauth"
    assert "--effort high" in agent.build_cli_flags()


def test_request_policy_preserves_codex_provider_and_prevents_retry_multiplication():
    original = {"config": {"model_provider": "custom", "features": {"fast_mode": False},
                "model_providers": {"custom": {"name": "Custom", "base_url": "https://example.test/v1",
                    "request_max_retries": 7, "stream_max_retries": 4, "env_key": "CUSTOM_KEY"}}}}
    result = configure("codex", original)
    provider = result["config"]["model_providers"]["custom"]
    assert provider["request_max_retries"] == 0 and provider["stream_max_retries"] == 50
    assert provider["supports_websockets"] is False
    assert provider["base_url"] == "https://example.test/v1" and provider["env_key"] == "CUSTOM_KEY"
    assert original["config"]["model_providers"]["custom"]["stream_max_retries"] == 4
    assert configure("codex", {}, base_url="https://gateway.test/v1")["config"]["model_providers"][
        "rlebench-openai"]["base_url"] == "https://gateway.test/v1"


def test_future_adapter_receives_the_same_policy(monkeypatch):
    class FutureAgent:
        @staticmethod
        def configure_request_policy(options, policy):
            assert policy == {"max_request_retries": 50, "usage_accounting": "reported-responses"}
            return {**options, "native_retries": policy["max_request_retries"]}

    monkeypatch.setitem(__import__("sys").modules, "future_agent", SimpleNamespace(Agent=FutureAgent))
    assert configure("future_agent:Agent", {"model_option": True}) == {
        "model_option": True, "native_retries": 50}
    assert request_policy()["usage_accounting"] == "reported-responses"


@pytest.mark.parametrize("agent,model,class_name", [
    ("cc", "anthropic/claude-test[1m]", "VertexClaudeCodeAgent"),
    ("kinex", "anthropic/claude-test", "KinexAgent"),
])
def test_vertex_endpoint_ships_credentials_by_adapter_not_by_environment(
    tasks, tmp_path, monkeypatch, agent, model, class_name,
):
    from harbor.agents.factory import AgentFactory
    from harbor.models.trial.config import AgentConfig

    credentials = tmp_path / "adc.json"
    credentials.write_text("{}")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(credentials))
    monkeypatch.setenv("ANTHROPIC_VERTEX_PROJECT_ID", "example-project")
    monkeypatch.delenv("CLOUD_ML_REGION", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unused-key")
    # An episode instruction template must be resolved by the adapter before its model call.
    (tasks / "01-task/tests").mkdir()
    (tasks / "01-task/tests/protocol.json").write_text(
        json.dumps({"episode_specs": [{"instruction_template": {"bindings": {}, "prompt": "goal"}}]}))
    config, _, unsets = runner.job_config(tasks, **options(
        tmp_path, agent=agent, model=model, endpoint="google/vertex"))
    configured = config["agents"][0]
    assert configured["model_name"] == model
    assert configured["kwargs"]["vertex"] == {"project": "example-project", "region": "global"}
    # Only Claude Code's request policy travels as agent environment; credentials never do.
    assert set(configured.get("env") or {}) <= {
        "CLAUDE_CODE_MAX_RETRIES", "CLAUDE_CODE_RETRY_WATCHDOG", "CLAUDE_CODE_RETRY_WATCHDOG_MAX_WAIT_MS"}
    assert str(credentials) not in json.dumps(config) and "unused-key" not in json.dumps(config)
    assert {"ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"} <= set(unsets)
    installed = AgentFactory.create_agent_from_config(
        AgentConfig.model_validate(configured), logs_dir=tmp_path / "logs")
    assert type(installed).__name__ == class_name
    assert installed.vertex == configured["kwargs"]["vertex"]


def test_vertex_endpoint_validates_project_credentials_and_model(tmp_path):
    credentials = tmp_path / "adc.json"
    credentials.write_text("{}")
    found = {"GOOGLE_APPLICATION_CREDENTIALS": str(credentials)}
    assert resolve("kinex", "anthropic/claude-test[1m]", "google/vertex", environ={
        **found, "ANTHROPIC_VERTEX_PROJECT_ID": "p", "CLOUD_ML_REGION": "us-east5"}).kwargs == {
        "vertex": {"project": "p", "region": "us-east5"}}
    with pytest.raises(ValueError, match="ANTHROPIC_VERTEX_PROJECT_ID"):
        resolve("cc", "anthropic/claude-test", "google/vertex", environ=found)
    with pytest.raises(ValueError, match="credentials not found"):
        resolve("cc", "anthropic/claude-test", "google/vertex", environ={
            "ANTHROPIC_VERTEX_PROJECT_ID": "p", "GOOGLE_APPLICATION_CREDENTIALS": str(tmp_path / "none")})
    for agent, model in (("cc", "openai/model"), ("kinex", "anthropic/a/b"), ("cc", "anthropic/m[2m]")):
        with pytest.raises(ValueError, match="Vertex AI (Claude )?models"):
            resolve(agent, model, "google/vertex", environ={**found, "ANTHROPIC_VERTEX_PROJECT_ID": "p"})


def test_kinex_gemini_on_vertex(tmp_path):
    credentials = tmp_path / "adc.json"
    credentials.write_text("{}")
    environ = {"ANTHROPIC_VERTEX_PROJECT_ID": "project", "GOOGLE_APPLICATION_CREDENTIALS": str(credentials)}
    result = resolve("kinex", "google/gemini-4-argon", "google/vertex", environ=environ)
    assert result.agent == "rlebench2.agent_adapters.kinex.adapter:KinexAgent"
    assert result.model == "google-vertex/gemini-4-argon"
    assert result.kwargs["vertex"] == {"project": "project", "region": "global"}
    assert "GOOGLE_API_KEY" in result.unsets


def test_antigravity_gemini_on_vertex(tmp_path):
    from rlebench2.agent_adapters.antigravity import VertexAntigravityAgent

    credentials = tmp_path / "adc.json"
    credentials.write_text("{}")
    environ = {"ANTHROPIC_VERTEX_PROJECT_ID": "project", "GOOGLE_APPLICATION_CREDENTIALS": str(credentials)}
    result = resolve("agy", "google/gemini-4-argon-medium", "google/vertex", environ=environ)
    assert result.agent == "rlebench2.agent_adapters.antigravity:VertexAntigravityAgent"
    assert result.model == "google/gemini-4-argon-medium"
    assert result.kwargs["vertex"] == {"project": "project", "region": "global"}
    with pytest.raises(ValueError, match="google/gemini-MODEL"):
        resolve("agy", "anthropic/claude", "google/vertex", environ=environ)
    agent = VertexAntigravityAgent(logs_dir=tmp_path, model_name=result.model, vertex=result.kwargs["vertex"],
                                   extra_env={"GOOGLE_APPLICATION_CREDENTIALS": str(credentials)})
    # The ADC switch never rides extra_env, whose values Harbor scrubs from every trial file.
    assert "AGY_ADC_AUTH" not in agent._extra_env and agent._use_adc_auth()
    assert agent._host_credentials == str(credentials)
    assert agent._extra_env["GOOGLE_APPLICATION_CREDENTIALS"] == "/tmp/agy-vertex/credentials.json"
