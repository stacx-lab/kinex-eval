"""Exercise the Harbor adapter against Kinex's real application with an offline provider."""

import asyncio
import base64
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from rlebench2.agent_adapters.kinex.adapter import KinexAgent
from rlebench2.agent_adapters.kinex.instructions import adapt_instruction
from rlebench2.agent_adapters.request_policy import request_policy
from rlebench2.usage import audit_usage, require_complete_usage


@pytest.fixture
def responses_session(tmp_path, request):
    kinex = Path(
        os.environ.get(
            "RLEBENCH_TEST_KINEX",
            Path(__file__).resolve().parents[1] / "third_party/kinex",
        )
    )
    kinex = kinex.resolve()
    node = shutil.which("node")
    if not node or not (kinex / "dist/cli.js").is_file():
        pytest.skip("requires Node and a built Kinex companion")
    calls, steps = [], []

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            if self.headers.get("Content-Encoding") == "zstd":
                body = subprocess.run(
                    [node, "--input-type=module", "-e",
                     "import {zstdDecompressSync} from 'node:zlib';"
                     "import {readFileSync} from 'node:fs';"
                     "process.stdout.write(zstdDecompressSync(readFileSync(0)));"],
                    input=body, capture_output=True, check=True, timeout=10,
                ).stdout
            calls.append(json.loads(body))
            step = (
                steps.pop(0)
                if steps
                else {"error": "503 persistent failure", "status": 503}
            )
            if step.get("delay"):
                time.sleep(step["delay"])
                return
            if step.get("status"):
                self.send_response(step["status"])
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    json.dumps(step.get("body", {"error": {"message": step.get("error", "")}})).encode()
                )
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            rid = f"resp_{len(calls)}"
            events = [
                {
                    "type": "response.created",
                    "response": {"id": rid, "status": "in_progress", "output": []},
                }
            ]
            if step.get("error"):
                events.append(
                    {
                        "type": "response.failed",
                        "response": {
                            "id": rid,
                            "status": "failed",
                            "error": {"message": step["error"]},
                        },
                    }
                )
            else:
                item = (
                    {
                        "id": f"fc_{len(calls)}",
                        "call_id": f"call_{len(calls)}",
                        "type": "function_call",
                        "name": step["tool"],
                        "arguments": json.dumps(step["args"]),
                        "status": "completed",
                    }
                    if step.get("tool")
                    else {
                        "id": f"msg_{len(calls)}",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "RECOVERED",
                                "annotations": [],
                            }
                        ],
                    }
                )
                events.append(
                    {
                        "type": "response.output_item.added",
                        "output_index": 0,
                        "item": {**item, "status": "in_progress", "content": []},
                    }
                )
                if step.get("tool"):
                    events.append(
                        {
                            "type": "response.function_call_arguments.delta",
                            "output_index": 0,
                            "delta": item["arguments"],
                        }
                    )
                else:
                    events.extend(
                        [
                            {
                                "type": "response.content_part.added",
                                "output_index": 0,
                                "content_index": 0,
                                "part": {
                                    "type": "output_text",
                                    "text": "",
                                    "annotations": [],
                                },
                            },
                            {
                                "type": "response.output_text.delta",
                                "output_index": 0,
                                "content_index": 0,
                                "delta": "RECOVERED",
                            },
                        ]
                    )
                events.append(
                    {
                        "type": "response.output_item.done",
                        "output_index": 0,
                        "item": item,
                    }
                )
                usage = (
                    None
                    if step.get("missing_usage")
                    else {
                        "input_tokens": 10,
                        "output_tokens": 2,
                        "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
                        "output_tokens_details": {"reasoning_tokens": 0},
                    }
                )
                events.append(
                    {
                        "type": "response.completed",
                        "response": {
                            "id": rid,
                            "status": "completed",
                            "output": [item],
                            "usage": usage,
                        },
                    }
                )
            self.wfile.write(
                "".join("data: " + json.dumps(e) + "\n\n" for e in events).encode()
            )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    request.addfinalizer(server.server_close)
    request.addfinalizer(server.shutdown)
    config_dir = tmp_path / "config/agent"
    config_dir.mkdir(parents=True)
    (config_dir / "models.json").write_text(
        json.dumps(
            {
                "providers": {
                    "openai": {
                        "api": "openai-responses",
                        "apiKey": "offline",
                        "baseUrl": f"http://127.0.0.1:{server.server_port}/v1",
                        "models": [
                            {
                                "id": "offline-model",
                                "name": "Offline",
                                "contextWindow": 64000,
                                "maxTokens": 1024,
                                "input": ["text"],
                                "reasoning": True,
                            }
                        ],
                    }
                }
            }
        )
    )
    config, prompt = tmp_path / "run.json", tmp_path / "prompt.txt"
    config.write_text(
        json.dumps(
            {
                "model": "openai/offline-model",
                "effort": "medium",
                "transport": "sse",
                "strict_usage": True,
                **request_policy(),
            }
        )
    )
    prompt.write_text("Use the requested tool once, then finish.")
    env = {
        **os.environ,
        "KINEX_CONFIG_DIR": str(config_dir.parent),
        "KINEX_DATA_DIR": str(tmp_path / "data"),
        "OPENAI_API_KEY": "offline",
        "RLEBENCH_PROVIDER_AUDIT": str(tmp_path / "provider-requests.jsonl"),
    }

    def run(sequence, provider_retries=0, api="openai-responses"):
        steps.extend(sequence)
        if api == "openai-codex-responses":
            models = json.loads((config_dir / "models.json").read_text())
            provider = models["providers"]["openai"]
            provider["api"] = api
            payload = base64.urlsafe_b64encode(json.dumps({
                "https://api.openai.com/auth": {"chatgpt_account_id": "offline"}
            }).encode()).decode().rstrip("=")
            provider["apiKey"] = f"offline.{payload}.offline"
            (config_dir / "models.json").write_text(json.dumps(models))
        (config_dir / "settings.json").write_text(
            json.dumps(
                {
                    "retry": {
                        "enabled": True,
                        "maxRetries": 2,
                        "baseDelayMs": 1,
                        "maxAgentDelayMs": 1,
                        "provider": {
                            "maxRetries": provider_retries,
                            "timeoutMs": 100
                            if any(step.get("delay") for step in sequence)
                            else 10000,
                        },
                    }
                }
            )
        )
        launcher = (
            Path(__file__).resolve().parents[1] / "src/rlebench2/agent_adapters/kinex/run.mjs"
        )
        result = subprocess.run(
            [node, str(launcher), str(kinex.resolve()), str(config), str(prompt)],
            cwd=tmp_path,
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
        )
        return result, calls

    return run


@pytest.mark.parametrize(
    "failure",
    [
        {"status": 503, "error": "service unavailable"},
        {"error": "request timed out"},
        {"error": "terminated"},
        {"delay": 0.4},
    ],
)
def test_retry_preserves_session_and_completed_tool(
    responses_session, tmp_path, failure
):
    result, calls = responses_session(
        [
            {
                "tool": "bash",
                "args": {"command": "printf 'executed\\n' >> tool-executions.txt"},
            },
            failure,
            {},
        ]
    )
    assert len(calls) == 3, result.stdout + result.stderr
    assert "RECOVERED" in result.stdout
    assert (tmp_path / "tool-executions.txt").read_text().splitlines() == ["executed"]
    assert calls[1]["input"] == calls[2]["input"]
    assert len(list((tmp_path / "data/agent/sessions").glob("*/*.jsonl"))) == 1
    assert result.returncode == 0, result.stdout + result.stderr
    values = audit_usage(tmp_path)
    assert values["unresolved_attempts"] == [] and values["input_tokens"] == 20
    assert values["known_input_tokens"] == 20
    assert values["accounting"] == "reported-responses"
    require_complete_usage(values)
    events = [json.loads(line) for line in (tmp_path / "provider-requests.jsonl").read_text().splitlines()]
    normalized = [event["response"]["usage"] for event in events
                  if event.get("usage_source") == "pi-normalized" and event["event"] == "message.completed"]
    assert len(normalized) == 2
    assert all(usage["input_tokens_details"] == {"cached_tokens": 0, "cache_write_tokens": 0}
               and usage["output_tokens_details"] == {"reasoning_tokens": 0} for usage in normalized)


def test_retry_exhaustion_is_bounded(responses_session):
    result, calls = responses_session(
        [{"status": 503, "error": "service unavailable"}] * 51,
        provider_retries=2,
    )
    assert len(calls) == 51, result.stdout + result.stderr
    assert result.returncode != 0


@pytest.mark.parametrize("recover", [True, False])
@pytest.mark.parametrize("failure", [
    {"status": 503, "body": {"detail": "Unable to verify access. Please try again."}},
    {"status": 500, "body": {"error": {
        "message": "native turn auth context mismatch: scopes", "type": "internal_error"}}},
])
def test_codex_retries_server_errors_50_times(responses_session, recover, failure):
    sequence = [failure] * 50 + [{}] if recover else [failure] * 51
    result, calls = responses_session(sequence, api="openai-codex-responses")
    assert len(calls) == 51, result.stdout + result.stderr
    assert ("RECOVERED" in result.stdout) == recover
    assert (result.returncode == 0) == recover


def test_strict_sse_stops_after_a_response_without_terminal_usage(
    responses_session, tmp_path
):
    result, calls = responses_session(
        [{"tool": "read", "args": {"path": "prompt.txt"}, "missing_usage": True}, {}]
    )
    assert result.returncode != 0
    assert len(calls) == 1
    values = audit_usage(tmp_path)
    assert values["unresolved_attempts"]
    assert values["input_tokens"] is None
    with pytest.raises(RuntimeError, match="incomplete"):
        require_complete_usage(values)


def test_provider_retry_does_not_block_next_tool_turn(responses_session, tmp_path):
    result, calls = responses_session(
        [
            {"status": 503, "error": "service unavailable"},
            {
                "tool": "bash",
                "args": {"command": "printf 'executed\\n' >> tool-executions.txt"},
            },
            {},
        ],
        provider_retries=1,
    )
    assert len(calls) == 3, result.stdout + result.stderr
    assert "RECOVERED" in result.stdout
    assert (tmp_path / "tool-executions.txt").read_text().splitlines() == ["executed"]
    assert calls[0]["input"] == calls[1]["input"]
    assert result.returncode == 0, result.stdout + result.stderr
    assert audit_usage(tmp_path)["input_tokens"] == 20
    require_complete_usage(audit_usage(tmp_path))


@pytest.mark.parametrize(
    "failure",
    [
        {"status": 401, "error": "invalid authentication"},
        {"status": 429, "error": "insufficient_quota"},
    ],
)
def test_permanent_errors_are_not_retried(responses_session, failure):
    result, calls = responses_session([failure, {}])
    assert result.returncode != 0
    assert len(calls) == 1


def test_adapter_runs_native_cli_with_literal_prompt_and_model_configuration(tmp_path, request):
    from rlebench2.task_harness.instructions import MARKER, resolve_instruction

    kinex = Path(os.environ.get("RLEBENCH_TEST_KINEX", Path(__file__).resolve().parents[1] / "third_party/kinex"))
    kinex = kinex.resolve()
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
            if command == "/opt/agent-python/bin/python -m rlebench2.workspace --instruction":
                return SimpleNamespace(return_code=0, stdout=json.dumps(resolved))
            if command == "/opt/agent-python/bin/python -m rlebench2.agent_adapters.kinex.workspace":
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
        native = "Pick up the " + ("green bottle", "red cup")[index] + " by 10 cm."
        goal = "Lift the {target} and return home."
        spec = {"task": {"id": "robodojo/general-pickup", "instruction": goal},
                "instruction_template": {"policy": "modified", "bindings": {"target": "target"},
                    "prompt": MARKER + instruction + "\n\n# Task: robodojo/general-pickup\n\n" + goal}}
        resolved = resolve_instruction(spec, {"task": {
            "id": spec["task"]["id"], "native_instruction": native, "context": {"target": ("green bottle", "red cup")[index]}}})
        context = SimpleNamespace()
        asyncio.run(agent.run(spec["instruction_template"]["prompt"], Environment(), context))
        trace = json.loads((agent.logs_dir / "trace.json").read_text())
        sessions.add(trace["info"]["id"])
        users = [message for message in trace["messages"]
                 if message["role"] == "user" and not message.get("context")]
        assert len(users) == 1
        assert users[0]["parts"][0]["text"] == adapt_instruction(resolved["prompt"]).rstrip("\n")
        initial_request = json.dumps(requests[index * 102])
        assert resolved["instruction"] in initial_request and native not in initial_request
        assert "{target}" not in initial_request
        assert MARKER.strip() not in initial_request
        assert context.n_input_tokens == 408 and context.n_output_tokens == 306
        assert len([m for m in trace["messages"] if m["role"] == "assistant"]) == 102
        assert context.metadata["max_steps"] is None
        assert context.metadata["model_recording"] is False
        assert context.metadata["compaction"] == "native"
        assert context.metadata["service_tier"] == agent.service_tier
        assert context.n_cache_tokens == 102
        assert context.metadata["token_usage"]["reasoning_output_tokens"] == 204
        assert context.metadata["token_usage"]["cache_write_input_tokens"] == 0
        assert context.metadata["token_usage"]["fresh_input_tokens"] == 306
        assert context.metadata["usage_source"] == "Harbor session metrics"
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


def test_vertex_fetch_routes_only_anthropic_messages(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is required for the Kinex launcher")
    launcher = Path(__file__).resolve().parents[1] / "src/rlebench2/agent_adapters/kinex/run.mjs"
    script = """
// The launcher path is not argv[1], which would start its entrypoint.
const { vertexFetch } = await import(process.env.RLE_KINEX_LAUNCHER);
const seen = [];
const fetch = async (url, init = {}) => {
  seen.push({ url: String(url), headers: Object.fromEntries(new Headers(init.headers)),
              body: init.body ? JSON.parse(init.body) : null });
  return new Response('{}');
};
const headers = { 'x-api-key': 'vertex-ai', 'anthropic-beta': 'example-beta', 'content-type': 'application/json' };
const post = body => ({ method: 'POST', headers, body: JSON.stringify(body) });
const global = vertexFetch(fetch, { project: 'p', region: 'global' }, async () => 'token');
await global('https://api.anthropic.com/v1/messages?beta=true', post({ model: 'claude-test', stream: true, max_tokens: 1 }));
await global('https://api.anthropic.com/v1/messages/count_tokens', post({ model: 'claude-test', messages: [] }));
await global('https://oauth2.googleapis.com/token', { method: 'POST', body: '{}' });
await vertexFetch(fetch, { project: 'p', region: 'us-east5' }, async () => 'token')(
  'https://api.anthropic.com/v1/messages', post({ model: 'claude-test', max_tokens: 1 }));
let rejected = null;
try { await global('https://api.anthropic.com/v1/models', { method: 'GET' }); } catch (error) { rejected = error.message; }
console.log(JSON.stringify({ seen, rejected }));
"""
    run = subprocess.run([node, "--input-type=module", "-e", script], text=True, capture_output=True,
                         timeout=60, env={**os.environ, "RLE_KINEX_LAUNCHER": str(launcher)})
    assert run.returncode == 0, run.stderr
    result = json.loads(run.stdout)
    stream, count, passthrough, regional = result["seen"]
    models = "https://aiplatform.googleapis.com/v1/projects/p/locations/global/publishers/anthropic/models"
    assert stream["url"] == models + "/claude-test:streamRawPredict"
    assert stream["body"] == {"anthropic_version": "vertex-2023-10-16", "stream": True, "max_tokens": 1}
    assert stream["headers"]["authorization"] == "Bearer token"
    assert stream["headers"]["anthropic-beta"] == "example-beta"
    assert "x-api-key" not in stream["headers"]
    assert count["url"] == models + "/count-tokens:rawPredict"
    assert count["body"] == {"model": "claude-test", "messages": []}
    assert passthrough["url"] == "https://oauth2.googleapis.com/token" and passthrough["body"] == {}
    assert regional["url"] == ("https://us-east5-aiplatform.googleapis.com/v1/projects/p/locations/us-east5"
                               "/publishers/anthropic/models/claude-test:rawPredict")
    assert result["rejected"] == "Anthropic API path unsupported on Vertex AI: /v1/models"


def test_vertex_mode_ships_private_credentials_only_for_the_run(tmp_path, monkeypatch):
    vertex = {"project": "example-project", "region": "global"}
    with pytest.raises(ValueError, match="anthropic or google-vertex model"):
        KinexAgent(tmp_path / "logs", model_name="openai/model", vertex=vertex)
    credentials = tmp_path / "adc.json"
    credentials.write_text('{"type": "authorized_user"}')
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(credentials))
    calls, uploads = [], {}

    class Environment:
        default_user = "agent"

        async def exec(self, command, cwd=None, env=None, user=None, timeout_sec=None):
            calls.append((command, env or {}, user))
            return SimpleNamespace(return_code=0, stdout="", stderr="")

        async def upload_file(self, source, target):
            uploads[target] = Path(source).read_text()

        async def download_file(self, source, target):
            Path(target).write_text(json.dumps({"messages": []}) if source.endswith(".json") else "")

    agent = KinexAgent(tmp_path / "logs", model_name="anthropic/claude-test", vertex=vertex)
    asyncio.run(agent.run("Plain goal", Environment(), SimpleNamespace()))
    remote = next(target for target in uploads if target.endswith("/vertex/credentials.json"))
    run_directory = remote.removesuffix("/vertex/credentials.json")
    assert uploads[remote] == credentials.read_text()
    assert (f"chown agent {remote} && chmod 600 {remote}", {}, "root") in calls
    launch = next(env for command, env, _ in calls if command.startswith("node "))
    assert launch["GOOGLE_APPLICATION_CREDENTIALS"] == remote
    assert launch["ANTHROPIC_API_KEY"] == "vertex-ai"
    assert str(credentials) not in json.dumps([env for _, env, _ in calls])
    configuration = next(text for target, text in uploads.items()
                         if target.startswith("/tmp/kinex-") and target.endswith(".json") and target != remote)
    assert json.loads(configuration)["vertex"] == vertex
    assert (f"rm -rf {run_directory}/vertex", {}, "root") in calls
