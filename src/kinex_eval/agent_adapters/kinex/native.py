"""Non-Pi hosts keep their own native event stream. Never claim Pi provider coverage."""

import json
import os
import shlex
from pathlib import Path


def login_files(host, subscription):
    if host == "codex" and subscription:
        home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
        yield home / "auth.json", ".codex/auth.json"
    if host == "antigravity":
        for name in ("antigravity-cli/antigravity-oauth-token", "config/config.json"):
            yield Path.home() / ".gemini" / name, ".gemini/" + name


async def run_native(agent, environment, context, remote, output, run_id):
    """One fresh host home per trial. Only transfer credentials for the selected host."""
    # Codex cannot create its executable aliases below /tmp.
    home = f"/home/agent/.kinex-run-{run_id}"
    host = agent.host
    variables = {**agent._extra_env, "HOME": home}
    context.metadata = {"host": host, "kinex_revision": agent.revision, "fresh_session": True,
                        "usage_source": "native host summary", "audit_complete": False}
    (agent.logs_dir / "effective-model.json").write_text(json.dumps({
        **context.metadata, "model": agent.model_name, "effort": agent.effort,
        "kinex_version": agent.installation["version"], "kinex_source": agent.installation.get("source"),
    }, indent=2))
    command = ["/opt/kinex/bin/kinex", "run", "--host", host, "--auto", "--mode", "json",
               "--job-result", f"{home}/result.json", "--model", agent.model_name.split("/", 1)[-1]]
    if agent.effort:
        command.extend(["--thinking", agent.effort])
    if agent.episode_timeout_sec:
        command.extend(["--timeout", str(agent.episode_timeout_sec)])
    command.extend(["--", (agent.logs_dir / "instruction.txt").read_text()])

    async def checked(cmd, **kw):
        result = await environment.exec(cmd, timeout_sec=15, **kw)
        if result.return_code:
            raise RuntimeError(f"Could not prepare {host} home")

    await checked(f"mkdir -m 700 {home}")
    try:
        if host == "codex":
            # The disposable agent container is the sandbox. Nested bwrap cannot run there.
            await checked("test -f /.dockerenv")
            profile = 'approval_policy="never"\nsandbox_mode="danger-full-access"\n'
            if not agent.subscription:
                endpoint = variables.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
                profile += ('model_provider="evaluation"\n[model_providers.evaluation]\nname="evaluation"\n'
                            f'base_url={json.dumps(endpoint)}\nwire_api="responses"\nenv_key="OPENAI_API_KEY"\n')
            await checked(f"mkdir {home}/.codex && printf %s {shlex.quote(profile)} > {home}/.codex/config.toml")
        if host == "claude":
            # Only grant the Kinex MCP namespace in this disposable agent sandbox.
            settings = shlex.quote(json.dumps({"permissions": {"allow": ["mcp__kinex__*"]}}))
            await checked(f"mkdir {home}/.claude && echo {settings} > {home}/.claude/settings.json")
        for local, relative in login_files(host, agent.subscription):
            if not local.is_file():
                raise ValueError(f"Missing {host} login: {local}")
            target = Path(home) / relative
            await checked(f"mkdir -p {target.parent}")
            await environment.upload_file(local, str(target))
            await checked(f"chown agent:agent {target} && chmod 600 {target}", user="root")
        result = await environment.exec(
            f"{shlex.join(command)} >{shlex.quote(output + '/events.jsonl')} "
            f"2>{shlex.quote(output + '/kinex.log')}", cwd="/workspace", env=variables)
        if result.return_code:
            raise RuntimeError(f"{host} exited {result.return_code}; inspect kinex.log")
        await environment.download_file(f"{home}/result.json", agent.logs_dir / "native-result.json")
        summary = json.loads((agent.logs_dir / "native-result.json").read_text())
        if summary.get("host") != host or summary.get("error") or summary.get("code") != 0:
            raise RuntimeError(f"Invalid {host} result")
        context.metadata["native_usage"] = summary.get("usage")
    finally:
        await environment.exec(f"rm -rf {home} {remote}", timeout_sec=10)
