"""Exercise the Harbor adapter against Kinex's real application with an offline provider."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from rlebench2.agents.kinex import KinexAgent
from rlebench2.agents.kinex_instructions import adapt_instruction
from rlebench2.usage import load_usage, require_complete_usage


def test_strict_sse_stops_after_a_response_without_terminal_usage(tmp_path, request):
    kinex = Path(os.environ.get("RLEBENCH_TEST_KINEX", Path(__file__).resolve().parents[1] / "third_party/kinex"))
    node = shutil.which("node")
    if not node or not (kinex / "dist/cli.js").is_file():
        pytest.skip("requires Node and a built Kinex companion")
    calls = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            events = [{"type": "response.created", "response": {"id": "dropped-response"}},
                      {"type": "response.failed", "response": {"id": "dropped-response",
                          "status": "failed", "error": {"message": "stream disconnected"}}}]
            self.wfile.write("".join("data: " + json.dumps(e) + "\n\n" for e in events).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    request.addfinalizer(server.server_close)
    request.addfinalizer(server.shutdown)
    configuration = tmp_path / "config/agent"
    configuration.mkdir(parents=True)
    (configuration / "models.json").write_text(json.dumps({"providers": {"openai": {
        "api": "openai-responses", "apiKey": "offline", "baseUrl": f"http://127.0.0.1:{server.server_port}/v1",
        "models": [{"id": "offline-model", "name": "Offline", "contextWindow": 64000,
                    "maxTokens": 1024, "input": ["text"], "reasoning": True}]}}}))
    config, prompt = tmp_path / "run.json", tmp_path / "prompt.txt"
    config.write_text(json.dumps({"model": "openai/offline-model", "effort": "medium",
                                 "transport": "sse", "strict_usage": True}))
    prompt.write_text("Reply briefly without tools.")
    launcher = Path(__file__).resolve().parents[1] / "src/rlebench2/agents/kinex_run.mjs"
    env = {**os.environ, "KINEX_CONFIG_DIR": str(configuration.parent),
           "KINEX_DATA_DIR": str(tmp_path / "data"), "OPENAI_API_KEY": "offline",
           "RLEBENCH_PROVIDER_AUDIT": str(tmp_path / "provider-requests.jsonl")}
    result = subprocess.run([node, str(launcher), str(kinex.resolve()), str(config), str(prompt)],
                            cwd=tmp_path, env=env, text=True, capture_output=True, timeout=30)
    assert result.returncode != 0, result.stdout + result.stderr
    assert len(calls) == 1
    values = load_usage(tmp_path)
    assert values["unresolved_attempts"]
    assert values["input_tokens"] is None
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(values)


def test_adapter_runs_native_cli_with_literal_prompt_and_model_configuration(tmp_path, request):
    kinex = Path(os.environ.get("RLEBENCH_TEST_KINEX", Path(__file__).resolve().parents[1] / "third_party/kinex"))
    node = shutil.which("node")
    if not node or not (kinex / "dist/cli.js").is_file():
        pytest.skip("requires Node and a built Kinex companion (npm ci && npm run build)")
    workspace, remote_logs = tmp_path / "workspace", tmp_path / "remote-logs"
    workspace.mkdir()
    remote_logs.mkdir()
    requests = []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(request)
            if getattr(server, "fail", False):
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":{"message":"offline provider failure","type":"invalid_request_error"}}')
                return
            step = (len(requests) - 1) % 102
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            base = {"id": f"reply-{len(requests)}", "object": "chat.completion.chunk",
                    "created": 1, "model": "offline-model"}
            if step < 101:
                delta = {"role": "assistant", "tool_calls": [{"index": 0, "id": f"call-{step}",
                    "type": "function", "function": {"name": "read", "arguments":
                        json.dumps({"path": "input.txt"})}}]}
                finish = "tool_calls"
            else:
                delta, finish = {"role": "assistant", "content": "done"}, "stop"
            rows = [{**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                    {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]},
                    {**base, "choices": [], "usage": {
                        "prompt_tokens": 4, "completion_tokens": 3,
                        "prompt_tokens_details": {"cached_tokens": 1},
                        "completion_tokens_details": {"reasoning_tokens": 2}}}]
            self.wfile.write(("".join("data: " + json.dumps(row) + "\n\n" for row in rows)
                              + "data: [DONE]\n\n").encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    request.addfinalizer(server.server_close)
    request.addfinalizer(server.shutdown)
    (workspace / "input.txt").write_text("offline tool fixture")
    calls = []

    class Environment:
        async def upload_file(self, source, destination):
            shutil.copyfile(source, destination)

        async def download_file(self, source, destination):
            shutil.copyfile(source, destination)

        async def exec(self, command, *, cwd=None, env=None, timeout_sec=30):
            calls.append((command, env))
            if command == "/opt/agent-python/bin/python -m rlebench2.agents.kinex_workspace":
                # Workspace projection has separate tests; this exercises the native application.
                return SimpleNamespace(return_code=0)
            variables = {**os.environ, **(env or {})}
            variables["PATH"] = os.pathsep.join((str(kinex / "bin"), str(Path(node).parent), os.environ["PATH"]))
            command = command.replace("/opt/kinex", str(kinex))
            command = command.replace("/opt/agent-python/bin/python", sys.executable)
            variables["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
            result = subprocess.run(command, shell=True, cwd=workspace, env=variables,
                                    capture_output=True, text=True, timeout=timeout_sec)
            return SimpleNamespace(return_code=result.returncode, stdout=result.stdout, stderr=result.stderr)

    agent = KinexAgent(tmp_path / "logs", model_name="openai/offline-model", reasoning_effort="high",
                       service_tier="default",
                       models={"providers": {"openai": {
                           "api": "openai-completions", "apiKey": "offline",
                           "baseUrl": f"http://127.0.0.1:{server.server_port}/v1",
                           "models": [{"id": "offline-model", "name": "Offline",
                                       "contextWindow": 64000, "maxTokens": 1024,
                                       "input": ["text"], "reasoning": True}]}}},
                       environment_logs_dir=remote_logs)
    sessions = set()
    marker = tmp_path / "unexpected-shell-expansion"
    for index in range(2):
        agent.service_tier = ("default", "priority")[index]
        instruction = f'--literal "quotes" $HOME $(touch {marker})\nEpisode {index}'
        context = SimpleNamespace()
        asyncio.run(agent.run(instruction, Environment(), context))
        trace = json.loads((agent.logs_dir / "trace.json").read_text())
        sessions.add(trace["info"]["id"])
        users = [message for message in trace["messages"]
                 if message["role"] == "user" and not message.get("context")]
        assert len(users) == 1
        assert users[0]["parts"][0]["text"] == adapt_instruction(instruction).rstrip("\n")
        assert context.n_input_tokens == 408 and context.n_output_tokens == 306
        assert len([m for m in trace["messages"] if m["role"] == "assistant"]) == 102
        assert context.metadata["max_steps"] is None
        assert context.metadata["model_recording"] is False
        assert context.metadata["compaction"] == "native"
        assert context.metadata["service_tier"] == agent.service_tier
        assert context.n_cache_tokens == 102
        assert context.metadata["token_usage"]["reasoning_output_tokens"] == 204
        assert context.metadata["token_usage"]["cache_write_input_tokens"] is None
        assert context.metadata["usage_source"] == "Pi normalized session usage"
        assert (agent.logs_dir / "session.jsonl").is_file()
        audit = [json.loads(line) for line in (agent.logs_dir / "provider-requests.jsonl").read_text().splitlines()]
        assert sum(row["event"] == "response.completed" for row in audit) == 102
    assert len(sessions) == 2
    assert not marker.exists()
    assert all("--enable-recording" not in command and "--record " not in command
               and "KINEX_OPENAI_SERVICE_TIER" not in env for command, env in calls
               if command.startswith("node "))
    assert all(not Path(env["KINEX_DATA_DIR"]).exists() for command, env in calls
               if command.startswith("node "))
    assert len(requests) == 204
    assert all(row["model"] == "offline-model" and row["reasoning_effort"] == "high" for row in requests)
    assert {row["service_tier"] for row in requests[:102]} == {"default"}
    assert {row["service_tier"] for row in requests[102:]} == {"priority"}
    server.fail = True
    with pytest.raises(RuntimeError, match="Kinex exited"):
        asyncio.run(agent.run("Offline failure", Environment(), SimpleNamespace()))
    trace = json.loads((agent.logs_dir / "trace.json").read_text())
    assert any(message.get("stopReason") == "error" for message in trace["messages"])
    assert json.loads((agent.logs_dir / "session-export.json").read_text())["complete"]
    audit = [json.loads(line) for line in (agent.logs_dir / "provider-requests.jsonl").read_text().splitlines()]
    assert any(row["event"] == "response.failed" for row in audit)
