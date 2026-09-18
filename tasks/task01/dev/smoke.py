"""Exercise generated Harbor tasks with real Docker/RoboEnv workers and no model."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import yaml

from rlebench2.agents.install import prepare_agent
from rlebench2.families import load
from rlebench2.io import read_json, write_json
from rlebench2.prepare import build_wheel, ensure_bun
from rlebench2.report import summarize

ROOT = Path(__file__).resolve().parents[3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roboenv", type=Path, default=ROOT / "third_party/RoboEnv")
    parser.add_argument("--kinex", type=Path, default=ROOT / "third_party/kinex")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--kinex-scripted", action="store_true", help="Use Kinex's offline scripted provider")
    args = parser.parse_args()
    project, kinex, out = args.roboenv.resolve(), args.kinex.resolve(), args.out.resolve()
    if out.exists():
        raise ValueError("Choose a fresh smoke output directory")
    out.mkdir(parents=True)
    wheels = out / "image/wheels"
    for source in (project, project / "runtime", ROOT):
        build_wheel(source, wheels)
    shutil.copy2(shutil.which("uv"), out / "image/uv")
    dockerfile = out / "image/Dockerfile"
    dockerfile.write_text('''FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv python3-numpy python3-yaml python3-jsonschema python3-pil && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv --system-site-packages /opt/sim-env && python3 -m venv --system-site-packages /opt/bootstrap && mkdir -p /opt/roboenv/runtime
COPY wheels/ /opt/wheels/
COPY uv /usr/local/bin/uv
RUN /opt/sim-env/bin/pip install --no-deps /opt/wheels/roboenv_runtime-*.whl && /opt/sim-env/bin/pip install 'jsonschema==4.26.0'
''')
    tag = "rlebench-task01-cpu:" + out.name.lower().replace("_", "-")
    subprocess.run(["docker", "build", "-t", tag, str(out / "image")], check=True)
    image = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}", tag], text=True).strip()
    deployment = out / "deployment.json"
    write_json(deployment, {"schema": "roboenv/deployment/1", "backend": "fakeshell",
                           "legacy_tree_required": False, "image": image, "mounts": [], "environment": {}})
    family = load(ROOT, "task01")
    config = family.configuration()
    config = replace(config, backend="fakeshell", name="cpu-smoke", selection="all",
                     protocol=replace(config.protocol, episodes=2, seeds=(0, 1), safety_timeout_sec=120),
                     environment={"max_steps": 50, "stop_on_success": True, "realtime": False})
    fixture = project / "tests/fixtures/native-toy"
    # Keep the source catalog to the intended fixture (no unrelated development YAML).
    source = out / "source"
    (source / "01-toy").mkdir(parents=True)
    (source / "01-toy/task.yaml").write_bytes((fixture / "task.yaml").read_bytes())
    taskset = out / "taskset"
    agent_image = prepare_agent(out / "agent-image",
                                      sdk_wheel=next(wheels.glob("roboenv-*.whl")),
                                      bench_wheel=next(wheels.glob("rlebench2-*.whl")),
                                      kinex=kinex, bun=ensure_bun(kinex, ROOT / "third_party"),
                                      uv=shutil.which("uv"))
    task_image = family.prepare_task_image(out / "task-image", deployment=deployment,
                                          sdk_wheel=next(wheels.glob("roboenv-*.whl")),
                                          bench_wheel=next(wheels.glob("rlebench2-*.whl")))
    generated = family.generate(config, source, fixture / "catalog", task_image["deployment"],
                               taskset, **agent_image)
    task = taskset / generated[0]["path"]
    compose_path = task / "environment/docker-compose.yaml"
    compose = yaml.safe_load(compose_path.read_text())
    compose["services"]["sim"].pop("deploy")
    compose_path.write_text(yaml.safe_dump(compose, sort_keys=False))
    for index in (1, 2):
        solution = task / f"steps/episode_{index:02d}/solution"
        solution.mkdir()
        script = solution / "solve.sh"
        script.write_text(r'''#!/bin/sh
set -eu
python - <<'PY'
import os
import shutil
from pathlib import Path
import roboenv
import json
env = roboenv.connect(os.environ['ROBOENV_ENDPOINT'])
session = env.status()['session']
assert not Path('.environment.json').exists()
assert not Path('devices').exists()
assert 'Solve the task efficiently.' in Path('instruction.md').read_text()
for name in ('AGENTS.md', 'CLAUDE.md', 'TASK.md', 'ENVIRONMENT.md'):
    assert not Path(name).exists(), name
if Path('.kinex').exists():
    assert Path('.kinex/devices/controller/driver.py').is_file()
    assert Path('.kinex/devices/_roboenv.py').is_file()
    assert not list(Path('.kinex/devices').glob('*/_roboenv.py'))
    connection = json.loads(Path('.kinex/devices/controller/connection.json').read_text())
    assert connection['session'] == session
    assert not Path('harness.md').exists()
    assert not Path('tools').exists() and not Path('skills').exists()
    resources = Path('.kinex')
else:
    assert 'roboenv.connect' in Path('harness.md').read_text()
    resources = Path('.')
memo = resources / 'memos/controller.md'
previous = resources / 'memos/previous-session'
assert previous.exists() is __EXPECT_PREVIOUS__
if previous.exists():
    assert memo.read_text() == 'The push succeeded; retain the controller.\n'
    assert previous.read_text() != session
previous.write_text(session)
try:
    Path('/run/rlebench/private').iterdir().__next__()
except PermissionError:
    pass
else:
    raise AssertionError('agent can inspect private evidence')
if Path('.kinex').exists():
    import subprocess
    import sys
    result = subprocess.run([
        sys.executable, '-I', '-S', str(Path('.kinex/devices/controller/driver.py').resolve()),
        'write', json.dumps({'target': [0.3]}),
    ], cwd='/tmp', capture_output=True, text=True, check=True)
    assert json.loads(result.stdout)['ok'], result.stdout
else:
    env.device('controller').write([0.3])
assert 'success' not in env.status()
assert env.stop()['success'] is True
memo.write_text('The push succeeded; retain the controller.\n')
PY
'''.replace('__EXPECT_PREVIOUS__', repr(index > 1)))
        script.chmod(0o755)
        if args.kinex_scripted:
            workdir = task / f"steps/episode_{index:02d}/workdir"
            (workdir / "smoke-solve.sh").write_text(script.read_text())
            write_json(workdir / "smoke-provider.json", [
                [{"type": "tool-call", "id": "solve", "name": "shell",
                  "input": {"command": "sh smoke-solve.sh"}},
                 {"type": "usage", "inputTokens": 10, "outputTokens": 5},
                 {"type": "finish", "reason": "tool_use"}],
                [{"type": "text-delta", "text": "Updated the controller memo in place."},
                 {"type": "finish", "reason": "end_turn"}],
            ])
    agent = {"name": "oracle"}
    if args.kinex_scripted:
        agent = {"import_path": "rlebench2.agents.kinex:KinexAgent", "model_name": "openai/gpt-5.5",
                 "env": {
                     "KINEX_PROVIDER": "fake", "KINEX_FAKE_SCRIPT": "/workspace/smoke-provider.json"}}
    config_path = out / "job.json"
    write_json(config_path, {"job_name": "cpu-smoke", "jobs_dir": str(out / "jobs"),
                            "tasks": [{"path": str(task)}], "agents": [agent],
                            "n_concurrent_trials": 1, "n_attempts": 1, "retry": {"max_retries": 0}})
    environment = {**os.environ, "PATH": str(Path(sys.executable).parent) + ":" + os.environ["PATH"]}
    subprocess.run(["harbor", "run", "-c", str(config_path)], check=True, env=environment)
    report = summarize(out / "jobs")
    if (len(report["trials"]) != 1 or report["trials"][0]["reward"] != 1
            or not report["trials"][0]["valid"]):
        raise RuntimeError("Synthetic Harbor run failed; inspect retained jobs")
    trial = report["trials"][0]
    if len(trial["episodes"]) != 2:
        raise RuntimeError("Missing episode evidence")
    if args.kinex_scripted:
        traces = [read_json(p) for p in (out / "jobs").glob("*/*/steps/*/agent/trace.json")]
        if len({t["info"]["id"] for t in traces}) != 2:
            raise RuntimeError("Kinex did not create two fresh sessions")
        if any(e["usage"]["n_input_tokens"] != 10 for e in trial["episodes"]):
            raise RuntimeError("Kinex usage was not collected")
    write_json(out / "acceptance.json", {"passed": True, "kind": "cpu-harbor-protocol",
                                        "harness": "kinex-scripted" if args.kinex_scripted else "oracle",
                                        "native_robocasa_validated": False})
    print(json.dumps({"passed": True, "out": str(out)}))


if __name__ == "__main__":
    main()
