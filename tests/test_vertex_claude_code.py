"""Claude Code on Vertex AI: only authentication differs from the benchmark ClaudeCodeAgent."""

import asyncio
from types import SimpleNamespace

import pytest

from rlebench2.agent_adapters.claude_code import ClaudeCodeAgent, VertexClaudeCodeAgent
from rlebench2.agent_adapters.request_policy import request_policy
from rlebench2.agent_adapters.vertex import upload_credentials

VERTEX = {"project": "example-project", "region": "global"}


def test_vertex_keeps_the_benchmark_request_policy():
    assert (VertexClaudeCodeAgent.configure_request_policy({}, request_policy())
            == ClaudeCodeAgent.configure_request_policy({}, request_policy()))


def test_vertex_environment_pins_every_model_alias(tmp_path):
    agent = VertexClaudeCodeAgent(logs_dir=tmp_path, model_name="anthropic/claude-test[1m]",
                                  vertex=VERTEX)
    env = agent._resolve_auth_env()
    assert env["CLAUDE_CODE_USE_VERTEX"] == "1"
    assert env["ANTHROPIC_VERTEX_PROJECT_ID"] == "example-project"
    assert env["CLOUD_ML_REGION"] == "global"
    assert env["GOOGLE_APPLICATION_CREDENTIALS"] == "/tmp/claude-code-vertex/credentials.json"
    for name in ("ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
                 "ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_DEFAULT_FABLE_MODEL",
                 "CLAUDE_CODE_SUBAGENT_MODEL"):
        assert env[name] == "claude-test[1m]"
    assert env["CLAUDE_CODE_SUBAGENT_MODEL_FORCE"] == env["CLAUDE_CODE_NO_MODEL_FALLBACK"] == "1"
    assert not any(key in env for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"))


@pytest.mark.parametrize("vertex", [None, {"project": "p"}, {"project": "", "region": "global"}])
def test_vertex_settings_are_required(tmp_path, vertex):
    with pytest.raises(ValueError, match="vertex must be"):
        VertexClaudeCodeAgent(logs_dir=tmp_path, model_name="anthropic/claude-test", vertex=vertex)


def test_credentials_are_private_to_the_agent_user(tmp_path):
    host = tmp_path / "adc.json"
    host.write_text('{"type": "authorized_user"}')
    calls = []

    class Environment:
        default_user = "agent"

        async def exec(self, command, user=None, timeout_sec=None):
            calls.append((command, user))
            return SimpleNamespace(return_code=0)

        async def upload_file(self, source, target):
            calls.append(("upload", str(source), target))

    remote = "/tmp/run/vertex/credentials.json"
    asyncio.run(upload_credentials(Environment(), {"GOOGLE_APPLICATION_CREDENTIALS": str(host)}.get,
                                   remote))
    assert calls == [
        ("mkdir -p /tmp/run/vertex && chmod 700 /tmp/run/vertex", None),
        ("upload", str(host), remote),
        (f"chown agent {remote} && chmod 600 {remote}", "root"),
    ]
