"""Subscription transport uses native Kinex credentials without retaining secrets in logs."""

import asyncio
import json
import stat
from types import SimpleNamespace

import pytest

from kinex_eval.agent_adapters.kinex.adapter import KinexAgent
from kinex_eval.agent_adapters.kinex.auth import subscription_auth
from kinex_eval.io import write_json
from kinex_eval.providers import resolve

ORIGINAL = {"type": "oauth", "access": "private-access", "refresh": "private-refresh",
            "expires": 1, "accountId": "account"}
REFRESHED = {**ORIGINAL, "access": "new-private-access", "refresh": "new-private-refresh",
             "expires": 9999999999999}


def test_subscription_endpoint_uses_native_login_without_api_key():
    result = resolve("openai/gpt-6-astra", "openai/codex", environ={
        "KINEX_DATA_DIR": "/host/kinex", "OPENAI_API_KEY": "ignored"})
    assert result.model == "openai-codex/gpt-6-astra"
    assert result.kwargs == {"subscription": True}
    assert result.env == {"KINEX_DATA_DIR": "/host/kinex"}
    assert set(result.unsets) == {"OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE"}


@pytest.mark.parametrize("failed", [False, True])
def test_subscription_refresh_survives_episode_and_failure(tmp_path, monkeypatch, failed):
    source = tmp_path / "host/auth.json"
    other = {"type": "api", "key": "unrelated-private-key"}
    write_json(source, {"openai-codex": ORIGINAL, "anthropic": other})
    original_bytes = source.read_bytes()
    original_stat = source.stat()
    monkeypatch.setenv("OPENAI_API_KEY", "ignored-api-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://ignored.example/v1")
    calls, uploads, auth_paths, remote_files = [], [], [], {}

    class Environment:
        default_user = "agent"

        async def upload_file(self, local, remote):
            data = json.loads(local.read_text()) if local.suffix == ".json" else local.read_text()
            remote_files[remote] = data
            if remote.endswith("/auth.json"):
                assert stat.S_IMODE(local.stat().st_mode) == 0o600
                assert set(data) == {"openai-codex"}
                uploads.append(data["openai-codex"])
                auth_paths.append(local)

        async def download_file(self, remote, local):
            if local.name == "provider-requests.jsonl":
                local.write_text("")
                return
            write_json(local, remote_files[remote] if remote.endswith("/auth.json") else {"messages": []})

        async def exec(self, command, **kwargs):
            # Harbor overlays the agent's env on every command it runs during the agent's turn.
            kwargs["env"] = {**(kwargs.get("env") or {}), **agent.extra_env}
            calls.append((command, kwargs))
            if command.startswith("node "):
                env = kwargs["env"]
                assert not env["OPENAI_API_KEY"] and not env["OPENAI_BASE_URL"]
                protected, options = calls[-2]
                assert options["user"] == "root" and "chmod 600" in protected
                # All three launcher inputs and any model/login files may arrive as root:0600.
                for filename in command.split(" >")[0].split():
                    if filename.startswith("/tmp/kinex-"):
                        assert filename in protected
                assert env["KINEX_DATA_DIR"] + "/agent/auth.json" in protected
                assert "KINEX_AUTH_JSON_PATH" not in env and env["KINEX_DATA_DIR"].startswith("/tmp/kinex-")
                remote_files[env["KINEX_DATA_DIR"] + "/agent/auth.json"] = {"openai-codex": REFRESHED}
                return SimpleNamespace(return_code=int(failed))
            return SimpleNamespace(return_code=0)

    agent = KinexAgent(tmp_path / "logs", model_name="openai-codex/gpt-6-astra", subscription=True,
                       extra_env={"KINEX_AUTH_JSON_PATH": str(source), "KINEX_DATA_DIR": "/host/kinex"})
    for _ in range(2):
        if failed:
            with pytest.raises(RuntimeError, match="Kinex exited"):
                asyncio.run(agent.run("solve task", Environment(), SimpleNamespace()))
        else:
            asyncio.run(agent.run("solve task", Environment(), SimpleNamespace()))
    assert uploads == [ORIGINAL, REFRESHED]
    protected = [(cmd, kwargs) for cmd, kwargs in calls if cmd.startswith("chown agent ")]
    assert len(protected) == 2
    assert all(kwargs["user"] == "root" and "chmod 600" in cmd for cmd, kwargs in protected)
    assert source.read_bytes() == original_bytes
    assert source.stat().st_mtime_ns == original_stat.st_mtime_ns
    assert source.stat().st_mode == original_stat.st_mode
    assert all(not path.exists() for path in auth_paths)
    runs = [kwargs["env"]["KINEX_DATA_DIR"] for cmd, kwargs in calls if cmd.startswith("node ")]
    assert len(set(runs)) == 2
    assert [kwargs["env"]["KINEX_DATA_DIR"] for cmd, kwargs in calls
            if "-m kinex_eval.agent_adapters.kinex.trace " in cmd] == runs
    assert sum(cmd.startswith("rm -rf ") for cmd, _ in calls) == 2
    logs = "".join(p.read_text() for p in (tmp_path / "logs").rglob("*") if p.is_file())
    assert "private" not in logs and "private" not in repr(calls)


@pytest.mark.parametrize("variable,suffix", [("KINEX_DATA_DIR", ""), ("XDG_DATA_HOME", "kinex")])
def test_native_auth_paths_leave_host_login_untouched(tmp_path, variable, suffix):
    source = tmp_path / suffix / "agent/auth.json"
    write_json(source, {"openai-codex": ORIGINAL})
    cache = {}
    with subscription_auth({variable: str(tmp_path)}.get, cache) as local:
        write_json(local, {"openai-codex": REFRESHED})
        write_json(source, {"openai-codex": {**REFRESHED, "accountId": "different-login"}})
    assert cache == REFRESHED
    assert json.loads(source.read_text())["openai-codex"]["accountId"] == "different-login"
    assert not local.exists()


@pytest.mark.parametrize("record", [None, {"type": "api", "key": "private"}, {"type": "oauth"}])
def test_missing_or_non_subscription_auth_has_actionable_error(tmp_path, record):
    source = tmp_path / "auth.json"
    if record:
        write_json(source, {"openai-codex": record})
    with pytest.raises(ValueError, match="/login"):
        with subscription_auth({"KINEX_AUTH_JSON_PATH": str(source)}.get, {}):
            pytest.fail("invalid login accepted")
    assert not list(tmp_path.glob("kinex-eval-kinex-auth-*"))


@pytest.mark.parametrize("expires,accepted", [(1001, True), (1000, False), (999, False)])
def test_access_only_native_login_requires_unexpired_token(tmp_path, monkeypatch, expires, accepted):
    monkeypatch.setattr("kinex_eval.agent_adapters.kinex.auth.time.time", lambda: 1)
    source = tmp_path / "auth.json"
    record = {**ORIGINAL, "refresh": "", "expires": expires}
    write_json(source, {"openai-codex": record})
    before = source.read_bytes()
    if accepted:
        with subscription_auth({"KINEX_AUTH_JSON_PATH": str(source)}.get, {}) as local:
            assert json.loads(local.read_text())["openai-codex"] == record
        assert not local.exists()
    else:
        with pytest.raises(ValueError, match="expired.*login"):
            with subscription_auth({"KINEX_AUTH_JSON_PATH": str(source)}.get, {}):
                pytest.fail("expired access-only login accepted")
    assert source.read_bytes() == before


def test_python_native_pi_login(tmp_path):
    source = tmp_path / "auth.json"
    write_json(source, {"openai-codex": ORIGINAL, "another": {"secret": "never export"}})
    with subscription_auth({"PI_CODING_AGENT_DIR": str(tmp_path)}.get, {}) as local:
        assert json.loads(local.read_text()) == {"openai-codex": ORIGINAL}
