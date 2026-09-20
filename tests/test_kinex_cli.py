"""Exercise the Harbor adapter against Kinex's real CLI with an offline provider."""

import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from rlebench2.agents.kinex import KinexAgent
from rlebench2.agents.kinex_instructions import adapt_instruction
from rlebench2.io import write_json


def test_adapter_runs_native_cli_with_literal_prompt_and_model_configuration(tmp_path):
    kinex = Path(__file__).resolve().parents[1] / "third_party/kinex"
    node = shutil.which("node")
    if not node or not (kinex / "dist/node/src/index.js").is_file():
        pytest.skip("requires Node and a built Kinex companion (npm ci && npm run build:node)")
    workspace, remote_logs = tmp_path / "workspace", tmp_path / "remote-logs"
    workspace.mkdir()
    remote_logs.mkdir()
    script = tmp_path / "provider.json"
    write_json(script, [[{"type": "finish", "reason": "tool_use"}]] * 101 +
                      [[{"type": "text-delta", "text": "done"},
                         {"type": "usage", "inputTokens": 4, "outputTokens": 3},
                         {"type": "finish", "reason": "end_turn"}]])
    calls = []

    class Environment:
        async def upload_file(self, source, destination):
            shutil.copyfile(source, destination)

        async def download_file(self, source, destination):
            shutil.copyfile(source, destination)

        async def exec(self, command, *, cwd=None, env=None, timeout_sec=30):
            calls.append((command, env))
            if command == "/opt/agent-python/bin/python -m rlebench2.agents.kinex_workspace":
                # Workspace projection has separate tests; this fixture exercises CLI transport.
                return SimpleNamespace(return_code=0)
            variables = {**os.environ, **(env or {})}
            variables["PATH"] = os.pathsep.join((str(kinex / "bin"), str(Path(node).parent), os.environ["PATH"]))
            result = subprocess.run(command, shell=True, cwd=workspace, env=variables,
                                    capture_output=True, text=True, timeout=timeout_sec)
            return SimpleNamespace(return_code=result.returncode, stdout=result.stdout, stderr=result.stderr)

    agent = KinexAgent(tmp_path / "logs", model_name="openai/offline-model", reasoning_effort="high",
                       models={"openai/offline-model": {"name": "Offline", "contextWindow": 64000,
                                                       "input": ["text"], "efforts": ["high"]}},
                       environment_logs_dir=remote_logs,
                       extra_env={"KINEX_PROVIDER": "fake", "KINEX_FAKE_SCRIPT": str(script)})
    sessions = set()
    marker = tmp_path / "unexpected-shell-expansion"
    for index in range(2):
        instruction = f'--literal "quotes" $HOME $(touch {marker})\nEpisode {index}'
        context = SimpleNamespace()
        asyncio.run(agent.run(instruction, Environment(), context))
        trace = json.loads((agent.logs_dir / "trace.json").read_text())
        sessions.add(trace["info"]["id"])
        users = [message for message in trace["messages"] if message["role"] == "user"]
        assert len(users) == 1
        assert users[0]["parts"][0]["text"] == adapt_instruction(instruction).rstrip("\n")
        assert context.n_input_tokens == 4 and context.n_output_tokens == 3
        assert len([m for m in trace["messages"] if m["role"] == "assistant"]) == 102
        assert context.metadata["max_steps"] is None
        assert context.metadata["model_recording"] is False
        assert context.metadata["compaction"] == "native"
        assert context.metadata["service_tier"] is None
    assert len(sessions) == 2
    assert not marker.exists()
    assert all("--enable-recording" not in command and "--record " not in command
               and "KINEX_OPENAI_SERVICE_TIER" not in env for command, env in calls
               if command.startswith("kinex run "))
    assert all(not Path(env["KINEX_DATA_DIR"]).exists() for command, env in calls
               if command.startswith("kinex run "))
