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

from kinex_eval.agent_adapters.kinex.adapter import KinexAgent
from kinex_eval.agent_adapters.kinex.instructions import adapt_instruction
from kinex_eval.agent_adapters.request_policy import request_policy
from kinex_eval.usage import require_complete_usage


def session_values(directory):
    """The usage of the one session a launcher run left under directory: Pi's counters, with the launcher's log."""
    from kinex_eval.agent_adapters.kinex.trace import trace
    from kinex_eval.usage import session_usage

    session, = (directory / "data/agent/sessions").glob("*/*.jsonl")
    rows = [json.loads(line) for line in session.read_text().splitlines() if line.strip()]
    events = [json.loads(line) for line in (directory / "provider-requests.jsonl").read_text().splitlines()]
    return session_usage(trace(rows), events)


@pytest.fixture
def responses_session(tmp_path, request):
    kinex = Path(
        os.environ.get(
            "KINEX_EVAL_TEST_KINEX",
            Path(__file__).resolve().parents[2] / "kinex",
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
        "KINEX_EVAL_PROVIDER_AUDIT": str(tmp_path / "provider-requests.jsonl"),
    }

    def run(sequence, provider_retries=0, api="openai-responses", *, model=None, effort=None,
            accounting=None, deadline=None, call_limit=None):
        steps.extend(sequence)
        if accounting or deadline or call_limit:
            settings = json.loads(config.read_text())
            if accounting:
                settings["usage_accounting"] = accounting
            if call_limit:
                settings["max_model_calls_per_trial"] = call_limit
            if deadline:
                settings["episode_timeout_sec"] = deadline
            config.write_text(json.dumps(settings))
        if model is not None or effort is not None:
            settings = json.loads(config.read_text())
            settings.update({key: value for key, value in (("model", model), ("effort", effort))
                             if value is not None})
            config.write_text(json.dumps(settings))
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
            Path(__file__).resolve().parents[1] / "src/kinex_eval/agent_adapters/kinex/run.mjs"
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


def test_handson_call_budget_stops_before_another_request(responses_session, tmp_path):
    result, calls = responses_session([{"tool": "bash", "args": {"command": "true"}}, {}], call_limit=1)
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(calls) == 1
    events = [json.loads(line) for line in (tmp_path / "provider-requests.jsonl").read_text().splitlines()]
    assert events[-1]["reason"] == "model_call_limit"


def test_high_effort_uses_native_model_catalog_with_offline_endpoint(responses_session, tmp_path):
    result, calls = responses_session([{}], model="openai/gpt-6-astra", effort="high")
    assert result.returncode == 0, result.stderr
    assert len(calls) == 1
    assert calls[0]["model"] == "gpt-6-astra"
    updates = [item["reasoning"]["effort"] for item in calls[0]["input"]
               if item.get("type") == "configuration_update" and "effort" in item.get("reasoning", {})]
    assert (updates[-1] if updates else calls[0]["reasoning"]["effort"]) == "high"
    events = [json.loads(line) for line in (tmp_path / "provider-requests.jsonl").read_text().splitlines()]
    assert [event["reasoning_effort"] for event in events if event["event"] == "request.prepared"] == ["high"]


def tool_names(call):
    return {tool.get("name") or tool["function"]["name"] for tool in call["tools"]}


def test_a_closed_book_session_declares_no_web_tool(responses_session, tmp_path):
    result, calls = responses_session([{}])
    assert result.returncode == 0, result.stderr
    # Kinex bundles a tool that searches the web through the provider.
    assert "web_search" in tool_names(calls[0]) and "read" in tool_names(calls[0])
    events = [json.loads(line) for line in (tmp_path / "provider-requests.jsonl").read_text().splitlines()]
    assert "closed_book" not in events[0]
    config = tmp_path / "run.json"
    config.write_text(json.dumps({**json.loads(config.read_text()), "closed_book": True,
                                  "denied_tools": ["web_search", "url_context"]}))
    result, calls = responses_session([{"tool": "read", "args": {"path": "prompt.txt"}}, {}])
    assert result.returncode == 0, result.stderr
    for call in calls[1:]:
        assert not tool_names(call) & {"web_search", "url_context"} and "read" in tool_names(call)
    events = [json.loads(line) for line in (tmp_path / "provider-requests.jsonl").read_text().splitlines()]
    started = [event for event in events if event["event"] == "session.started"][-1]
    assert started["closed_book"] is True and started["denied_tools"] == ["web_search", "url_context"]


@pytest.mark.parametrize("ending", ["finished", "wall_time_limit"])
def test_robodojo_clean_session_after_http_failure_or_budget_stop(responses_session, tmp_path, ending):
    sequence = [{"status": 503, "error": "service unavailable"}, {}]
    deadline = None
    if ending == "wall_time_limit":
        sequence = [{"tool": "bash", "args": {"command": "sleep 10"}}]
        deadline = 2
    result, _ = responses_session(sequence, accounting="successful-responses", deadline=deadline)
    assert result.returncode == 0, result.stdout + result.stderr
    values = session_values(tmp_path)
    require_complete_usage(values)
    assert values["input_tokens"] == 10 and values["output_tokens"] == 2
    assert values["session_complete"] is True
    if ending == "finished":
        assert len(values["excluded_failed_attempts"]) == 1
    events = [json.loads(line) for line in (tmp_path / "provider-requests.jsonl").read_text().splitlines()]
    assert events[-1] == {**events[-1], "event": "session.completed", "reason": ending}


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
    values = session_values(tmp_path)
    assert values["usage_source"] == "pi-normalized" and values["request_attempts"] == 3
    assert values["unresolved_attempts"] == [] and values["input_tokens"] == 20
    assert values["known_input_tokens"] == 20
    assert values["accounting"] == "reported-responses"
    require_complete_usage(values)
    events = [json.loads(line) for line in (tmp_path / "provider-requests.jsonl").read_text().splitlines()]
    normalized = [event["response"]["usage"] for event in events
                  if event.get("usage_source") == "pi-normalized" and event["event"] == "response.completed"]
    assert len(normalized) == 2
    assert all(usage["input_tokens_details"] == {"cached_tokens": 0, "cache_write_tokens": 0}
               and usage["output_tokens_details"] == {"reasoning_tokens": 0} for usage in normalized)


@pytest.mark.parametrize("api", ["openai-responses", "openai-codex-responses"])
def test_image_audit_matches_provider_input_without_copying_image(responses_session, tmp_path, api):
    import hashlib

    models_file = tmp_path / "config/agent/models.json"
    models = json.loads(models_file.read_text())
    models["providers"]["openai"]["models"][0]["input"] = ["text", "image"]
    models_file.write_text(json.dumps(models))
    (tmp_path / "sensor.png").write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    ))
    result, calls = responses_session([{"tool": "read", "args": {"path": "sensor.png"}}, {}], api=api)
    assert result.returncode == 0, result.stdout + result.stderr
    image, = [part for item in calls[-1]["input"]
              for field in ["content", "output"] if isinstance(item.get(field), list)
              for part in item[field]
              if part.get("type") == "input_image"]
    events = [json.loads(line) for line in (tmp_path / "provider-requests.jsonl").read_text().splitlines()]
    prepared = [event for event in events if event["event"] == "request.prepared"]
    assert prepared[0]["input_images"] == []
    observed, = prepared[-1]["input_images"]
    assert observed["source"] == "inline"
    assert observed["image_sha256"] == hashlib.sha256(
        json.dumps(image["image_url"], separators=(",", ":")).encode()
    ).hexdigest()
    assert image["image_url"] not in json.dumps(events)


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
    assert session_values(tmp_path)["input_tokens"] == 20
    require_complete_usage(session_values(tmp_path))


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
    from kinex_eval.task_harness.instructions import MARKER, resolve_instruction

    kinex = Path(os.environ.get("KINEX_EVAL_TEST_KINEX", Path(__file__).resolve().parents[2] / "kinex"))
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
            if command == "/opt/agent-python/bin/python -m kinex_eval.workspace --instruction":
                return SimpleNamespace(return_code=0, stdout=json.dumps(resolved))
            if command == "/opt/agent-python/bin/python -m kinex_eval.agent_adapters.kinex.workspace":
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
