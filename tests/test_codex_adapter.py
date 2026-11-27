"""Exercise stock Codex retry limits against an offline Responses server."""

import json
import os
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import toml
from harbor.models.agent.context import AgentContext

from kinex_eval.agent_adapters.codex import CodexAgent
from kinex_eval.agent_adapters.request_policy import configure
from kinex_eval.usage import load_usage, require_complete_usage


@pytest.mark.parametrize("recover", [True, False])
@pytest.mark.parametrize("cache_write", [None, 0, 7])
def test_stock_codex_retries_fifty_times_without_replaying_tools(tmp_path, recover, cache_write):
    binary = os.environ.get("KINEX_EVAL_TEST_CODEX")
    if not binary:
        pytest.skip("set KINEX_EVAL_TEST_CODEX to a native Codex binary for offline integration")
    calls = []
    failures = 50 if recover else 51

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            calls.append(json.loads(body))
            # Complete a real tool before encountering the transport outage.
            if 2 <= len(calls) <= failures + 1:
                self.send_response(503)
                self.send_header("Content-Type", "application/json")
                self.send_header("Retry-After", "0")
                self.end_headers()
                self.wfile.write(b'{"error":{"message":"offline transient server error"}}')
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            if len(calls) == 1:
                item = {"type": "custom_tool_call", "id": "ctc_1", "call_id": "call_1",
                        "name": "exec", "status": "completed",
                        "input": 'text(await tools.exec_command({cmd:"echo executed >> marker.txt"}));'}
            else:
                item = {"id": "msg_1", "type": "message", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": "RECOVERED", "annotations": []}]}
            rid = f"resp_{len(calls)}"
            events = [
                {"type": "response.created", "response": {"id": rid, "status": "in_progress", "output": []}},
                {"type": "response.output_item.added", "output_index": 0, "item": item},
                {"type": "response.output_item.done", "output_index": 0, "item": item},
                {"type": "response.completed", "response": {"id": rid, "status": "completed", "output": [item],
                 "usage": {"input_tokens": 10, "output_tokens": 2, "total_tokens": 12,
                           "input_tokens_details": {"cached_tokens": 2, **(
                               {"cache_write_tokens": cache_write} if cache_write is not None else {})},
                           "output_tokens_details": {"reasoning_tokens": 0}}}},
            ]
            for event in events:
                self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    home = tmp_path / "codex-home"
    home.mkdir()
    config = configure("codex", {}, base_url=f"http://127.0.0.1:{server.server_port}/v1")["config"]
    config.update(cli_auth_credentials_store="file", web_search="disabled",
                  features={"plugins": False})
    (home / "config.toml").write_text(toml.dumps(config))
    (home / "auth.json").write_text(json.dumps({"OPENAI_API_KEY": "offline"}))
    env = {key: value for key, value in os.environ.items()
           if not any(prefix in key for prefix in ("OPENAI", "CODEX", "ANTHROPIC"))}
    env.update(CODEX_HOME=str(home), OPENAI_API_KEY="offline")
    try:
        run = subprocess.run([binary, "exec", "--strict-config", "--dangerously-bypass-approvals-and-sandbox",
                              "--skip-git-repo-check", "--model", "gpt-6-astra", "--json",
                              "Execute the requested tool once, then finish."],
                             env=env, cwd=tmp_path, text=True, capture_output=True, timeout=90)
    finally:
        server.shutdown()
        server.server_close()
    (tmp_path / "codex.txt").write_text(run.stdout)
    assert len(calls) == 52, run.stdout + run.stderr  # One tool response, then 51 request attempts.
    assert (run.returncode == 0) == recover, run.stdout + run.stderr
    assert (tmp_path / "marker.txt").read_text().splitlines() == ["executed"]
    assert all(call["input"] == calls[1]["input"] for call in calls[1:])
    sessions = list((home / "sessions").rglob("*.jsonl"))
    assert len(sessions) == 1
    shutil.copytree(home / "sessions", tmp_path / "sessions")
    CodexAgent(tmp_path, model_name="openai/gpt-6-astra").populate_context_post_run(AgentContext())
    usage = load_usage(tmp_path)
    assert usage["input_tokens"] == (20 if recover else 10)
    assert usage["response_count"] == (2 if recover else 1)
    responses = 2 if recover else 1
    # The native CLI preserves positive writes, but defaults an absent raw
    # counter to zero. Native coverage must not be presented as raw coverage.
    assert usage["cache_write_input_tokens"] == (cache_write or 0) * responses
    assert usage["cache_read_input_tokens"] == 2 * responses
    assert usage["fresh_input_tokens"] == (8 - (cache_write or 0)) * responses
    assert usage["cache_write_basis"] == "codex-native-counter"
    if recover:
        require_complete_usage(usage)
    else:
        assert usage["failed_turns"] == 1
        require_complete_usage(usage)
