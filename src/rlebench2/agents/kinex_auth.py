"""Pass Kinex's Pi OpenAI Codex OAuth record through a private temporary file."""

import json
import tempfile
from contextlib import contextmanager
from pathlib import Path


def oauth(data):
    record = data.get("openai-codex") if isinstance(data, dict) else None
    if (not isinstance(record, dict) or record.get("type") != "oauth"
            or not all(isinstance(record.get(key), str) and record[key]
                       for key in ("access", "refresh"))
            or not isinstance(record.get("expires"), (int, float))):
        raise ValueError("Kinex OpenAI subscription login missing; run "
                         "`kinex` and use `/login` to select OpenAI Codex")
    return record


@contextmanager
def subscription_auth(get_env, cache):
    if not cache:
        data_dir = get_env("KINEX_DATA_DIR") or str(
            Path(get_env("XDG_DATA_HOME") or Path.home() / ".local/share") / "kinex")
        source = Path(get_env("KINEX_AUTH_JSON_PATH") or Path(data_dir) / "agent/auth.json").expanduser()
        if not source.is_file():
            raise ValueError(f"Kinex auth.json not found: {source}; run `kinex` and use `/login`")
        cache.update(oauth(json.loads(source.read_text())))
    with tempfile.TemporaryDirectory(prefix="rlebench-kinex-auth-") as directory:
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
