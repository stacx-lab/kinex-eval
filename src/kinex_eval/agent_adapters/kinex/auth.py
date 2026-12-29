"""Pass Kinex's Pi OpenAI Codex OAuth record through a private temporary file."""

import json
import math
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path


def oauth(data):
    record = data.get("openai-codex") if isinstance(data, dict) else None
    if (not isinstance(record, dict) or record.get("type") != "oauth"
            or not isinstance(record.get("access"), str) or not record["access"]
            or not isinstance(record.get("refresh"), str)
            or type(record.get("expires")) not in (int, float)
            or not math.isfinite(record["expires"])):
        raise ValueError("Kinex OpenAI subscription login missing; run "
                         "`kinex` and use `/login` to select OpenAI Codex")
    if not record["refresh"] and record["expires"] <= time.time() * 1000:
        raise ValueError("Kinex access-only subscription login expired; use `/login` again")
    return record


@contextmanager
def subscription_auth(get_env, cache):
    if not cache:
        data_dir = get_env("KINEX_DATA_DIR") or str(
            Path(get_env("XDG_DATA_HOME") or Path.home() / ".local/share") / "kinex")
        source = Path(get_env("KINEX_AUTH_JSON_PATH") or Path(data_dir) / "agent/auth.json").expanduser()
        if not get_env("KINEX_AUTH_JSON_PATH") and not get_env("KINEX_DATA_DIR"):
            agent_dir = get_env("PI_CODING_AGENT_DIR")
            native = Path(agent_dir or Path.home() / ".pi/agent").expanduser() / "auth.json"
            if agent_dir or not source.is_file():
                source = native
        if not source.is_file():
            raise ValueError(f"Kinex auth.json not found: {source}; run `kinex` and use `/login`")
        cache.update(oauth(json.loads(source.read_text())))
    with tempfile.TemporaryDirectory(prefix="kinex-eval-kinex-auth-") as directory:
        local = Path(directory) / "auth.json"
        local.touch(mode=0o600)
        local.write_text(json.dumps({"openai-codex": cache}))
        try:
            yield local
        finally:
            # Keep refreshes only in this adapter's memory, never in the host login file.
            updated = oauth(json.loads(local.read_text()))
            cache.clear()
            cache.update(updated)
