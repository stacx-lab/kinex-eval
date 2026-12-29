"""Run external hosts in isolated homes and collect their terminal usage."""

import json
import os
import shlex
import time
from pathlib import Path

from kinex_eval.io import read_json, write_json
from kinex_eval.usage import aggregate, save_usage

from .native_usage import antigravity_result, native_totals


def login_files(host, subscription):
    if host == "codex" and subscription:
        home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
        yield home / "auth.json", ".codex/auth.json"
    if host == "antigravity":
        base = Path.home() / ".gemini"
        yield base / "antigravity-cli/antigravity-oauth-token", ".gemini/antigravity-cli/antigravity-oauth-token"
        if (base / "config/config.json").is_file():
            yield base / "config/config.json", ".gemini/config/config.json"


def claude_token():
    """Only the access token crosses the container boundary. Never copy refresh credentials."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
    path = home / ".credentials.json"
    if path.is_file():
        login = read_json(path).get("claudeAiOauth") or {}
        if login.get("accessToken") and login.get("expiresAt", 0) > time.time() * 1000:
            return login["accessToken"]
    if token := os.getenv("CLAUDE_CODE_OAUTH_TOKEN"):
        return token
    raise ValueError("Sign in with claude auth login or set CLAUDE_CODE_OAUTH_TOKEN")


def check_login(host, subscription):
    """Check for local credentials before allocating simulators or scheduling retries."""
    if host == "claude" and subscription:
        claude_token()
    for local, _ in login_files(host, subscription):
        if not local.is_file():
            raise ValueError(f"Missing {host} login: {local}")


async def prepare_home(agent, environment, home, variables):
    async def checked(cmd, **kw):
        result = await environment.exec(cmd, timeout_sec=15, **kw)
        if result.return_code:
            raise RuntimeError(f"Could not prepare {agent.host} home")

    if agent.host == "codex":
        # The disposable agent container is the sandbox. Nested bwrap cannot run there.
        await checked("test -f /.dockerenv")
        profile = 'approval_policy="never"\nsandbox_mode="danger-full-access"\n'
        if not agent.subscription:
            endpoint = variables.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
            profile += ('model_provider="evaluation"\n[model_providers.evaluation]\nname="evaluation"\n'
                        f'base_url={json.dumps(endpoint)}\nwire_api="responses"\nenv_key="OPENAI_API_KEY"\n')
        await checked(f"mkdir {home}/.codex && printf %s {shlex.quote(profile)} > {home}/.codex/config.toml")
    elif agent.host == "claude":
        if agent.subscription:
            variables["CLAUDE_CODE_OAUTH_TOKEN"] = claude_token()
        settings = shlex.quote(json.dumps({"permissions": {"allow": ["mcp__kinex__*"]}}))
        await checked(f"mkdir {home}/.claude && echo {settings} > {home}/.claude/settings.json")
    else:
        # Non-interactive permission mode is local to the disposable agent container.
        await checked("test -f /.dockerenv && command -v agy")
        shim = shlex.quote('#!/bin/sh\nexec agy --no-server --dangerously-skip-permissions "$@"\n')
        await checked(f"printf %s {shim} > {home}/run-agy && chmod 700 {home}/run-agy")
        variables["KINEX_NATIVE_EXECUTABLE"] = f"{home}/run-agy"
    for local, relative in login_files(agent.host, agent.subscription):
        target = Path(home) / relative
        await checked(f"mkdir -p {target.parent}")
        await environment.upload_file(local, str(target))
        await checked(f"chown agent:agent {target} && chmod 600 {target}", user="root")


async def collect(agent, environment, home, output, context):
    host, logs = agent.host, agent.logs_dir
    path = logs / "native-result.json"
    parts, pricing = [], agent.pricing
    if host == "antigravity":
        events = logs / "events.jsonl"
        await environment.download_file(output + "/events.jsonl", events)
        with events.open() as stream:
            summary, parts = antigravity_result(stream)
        write_json(path, summary)
    else:
        await environment.download_file(f"{home}/result.json", path)
        summary = read_json(path)
    if summary.get("host") != host or summary.get("error") or summary.get("code") != 0:
        raise RuntimeError(f"Invalid {host} result")
    if host != "claude":
        # Keep the terminal counters even when a CLI omits its optional pricing detail.
        try:
            result = await environment.exec(
                "/opt/agent-python/bin/python -m kinex_eval.agent_adapters.kinex.native_usage "
                + shlex.quote(agent.model_name), cwd=home, timeout_sec=30)
            if not result.return_code:
                detail = json.loads(result.stdout)
                pricing = pricing or detail.get("pricing")
                if host == "codex":
                    parts = detail.get("parts", [])
        except (OSError, ValueError, TimeoutError):
            agent.logger.warning("Could not collect optional %s pricing detail", host)
    values = native_totals(host, summary, parts)
    save_usage(agent, context, values, pricing=pricing, reported_cost=summary.get("cost"))


async def run_native(agent, environment, context, output, instruction, run_id):
    # Codex cannot create its executable aliases below /tmp.
    home = f"/home/agent/.kinex-run-{run_id}"
    host = agent.host
    variables = {**agent._extra_env, "HOME": home}
    context.metadata = {"host": host, "kinex_revision": agent.revision, "fresh_session": True,
                        "usage_source": "native host summary"}
    write_json(agent.logs_dir / "effective-model.json", {
        **context.metadata, "model": agent.model_name, "effort": agent.effort, "pricing": agent.pricing,
        "kinex_version": agent.installation["version"], "kinex_source": agent.installation.get("source"),
    })
    command = ["/opt/kinex/bin/kinex", "run", "--host", host, "--auto", "--mode", "json",
               "--model", agent.model_name.split("/", 1)[-1]]
    if host != "antigravity":
        command.extend(["--job-result", f"{home}/result.json"])
    if agent.effort:
        command.extend(["--thinking", agent.effort])
    if agent.episode_timeout_sec:
        command.extend(["--timeout", str(agent.episode_timeout_sec)])
    command.extend(["--", instruction])
    created = await environment.exec(f"mkdir -m 700 {home}", timeout_sec=15)
    if created.return_code:
        raise RuntimeError(f"Cannot create {host} home")
    try:
        await prepare_home(agent, environment, home, variables)
        result = await environment.exec(
            f"{shlex.join(command)} >{shlex.quote(output + '/events.jsonl')} "
            f"2>{shlex.quote(output + '/kinex.log')}", cwd="/workspace", env=variables)
        if result.return_code:
            check = await environment.exec(
                "tail -c 4096 " + shlex.join([output + "/kinex.log", output + "/events.jsonl"])
                + " | grep -Eiq 'HTTP (401|403)|unauthorized|authentication.failed|failed to authenticate|invalid api.key'")
            write_json(agent.logs_dir / "usage-audit.json",
                       {**aggregate([], host), "authorization_failed": check.return_code == 0})
            raise RuntimeError(f"{host} exited {result.return_code}; inspect kinex.log")
        await collect(agent, environment, home, output, context)
    finally:
        await environment.exec(f"rm -rf {home}", timeout_sec=10)
