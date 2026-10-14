# RLE-Bench

Robotics tasks for coding agents, run through Harbor. RoboEnv owns simulation
and native verdicts; `rlebench2` owns task protocols, workspaces, and reporting.

Benchmark **`0.10.3-native-steps`** contains **164 tasks across six families**, with one
fresh episode per task and an eight-hour agent wall limit. Manifests specify
seeds and initialization selectors; the default seed is 0 with explicit per-task
exceptions. All catalog tasks are selected by default.

| Family | Tasks | Control budget |
|---|---:|---|
| [RoboCasa](tasks/task01/README.md) | 10 | 6,000 steps at 20 Hz |
| [LIBERO](tasks/task02/README.md) | 40 | 600 agent steps + five initialization steps |
| [RoboTwin](tasks/task03/README.md) | 50 | Official per-task integers: 400–1,700 |
| [RoboDojo](tasks/task04/README.md) | 42 | 1,875 frames at 25 Hz |
| [BEHAVIOR](tasks/task05/README.md) | 10 | 5,867–39,090 frames |
| [SIMPLE G1](tasks/task06/README.md) | 12 | 3,750 intervals at 50 Hz |

See [control budgets](docs/task-budgets.md) for sources, unit conventions,
benchmark overrides, and result publication requirements. Equal RoboTwin integer
limits do not imply equal native policy-action duration.

Task08–10 add **132 native-interface tasks** through RoboBridge, using the same
shared harness and task02–04 protocols: LIBERO (40), RoboTwin (50), and RoboDojo
(42). They expose native observations/actions and calibration through the SDK/CLI.
Their distinct version is `0.10.3-robobridge`; see [native integration](docs/robobridge.md).
Use `make sim-native-libero` and `make task08`, or the corresponding RoboTwin/task09
and RoboDojo/task10 targets.

## Setup

Requires Linux, Python 3.12, uv, Docker Compose, and NVIDIA Container Toolkit
for GPU simulators. Companion sources default to `../RoboEnv`, `../robobridge` and `../kinex`;
populated `third_party/` copies or symlinks are reused.

```sh
make install
source .venv/bin/activate
rlebench doctor --docker
make sim-robocasa
make task01
```

Simulator preparation is explicit. Rebuild the simulator after native runtime,
dependency or asset changes; task, SDK and agent changes require task preparation.
Use `make task01-assets` to regenerate task files against existing prepared images.
Other families expose matching `sim-*`, `taskNN` and `taskNN-assets` targets.

Use current RoboEnv and Kinex companions. Kinex standalone uses Pi, `@kinex/core`
and `@kinex/setup`. Prepared receipts retain source identities, including local
changes. Existing images and frozen runs keep their original sources. See
[architecture](docs/architecture.md) for the runtime and device contracts.

## Run

Export the endpoint's credentials, then select an agent and model:

```sh
rlebench list task01
rlebench run task01 -a cc -m anthropic/MODEL --device cuda:0
rlebench run task01 -a codex -m openai/MODEL -e openai/api --device cuda:0
rlebench run task02 -a kinex -m openai/MODEL --reasoning-effort low --service-tier default
rlebench run task01/01-load-condiments-in-fridge -a kinex -m openai/MODEL --dry-run
rlebench summarize jobs
```

Targets accept family names, individual tasks, prepared directories, or directories
containing Harbor tasks. Multiple overlapping targets run each task once. GPU
pools (`--device cuda:0 cuda:1`) run one task per device; `--jobs N` controls CPU
concurrency for compatible tasks. The default device is `cuda:0`.

`--dry-run` inspects configuration without launching containers or models.
`--name NAME` names the job; `-o PATH` selects its output directory. Extra Harbor
options follow `--`. Each episode starts a fresh conversation. See
[agents and endpoints](docs/agents.md) for authentication, request policy,
model settings and isolated Kinex source variants.

## Configuration and cleanup

Manifests under `tasks/taskNN/` define selection, episodes, seeds and budgets.
For a run-specific protocol, copy a manifest into ignored `.local/` and pass
`--config PATH` to `prepare` or `generate`. LIBERO requires matching initial-state
indices. `--ids ID ...` selects explicit tasks;
`--out PATH` selects an empty preparation directory. Regenerate tasks after changes.

```sh
make task01-clean ARGS=--dry-run
make task01-clean
make sim-robocasa-clean
```

Cleanup removes owned generated outputs and images. It preserves companion
sources, assets and job evidence, and refuses to force-delete images in use.
Simulator cleanup is separate from task cleanup.

All manifests enable owner spectator recording. Original MP4s, recording
manifests and frame mappings are archived in `verifier/evidence.tar.gz`;
`verifier/artifacts.json` reports recording/export failures separately from native
scores. Set `environment.recording: false` in an explicit config to disable it.
See [evidence and storage](docs/architecture.md#evidence-and-storage).

## Development and source releases

```sh
make test
make lint
make dist
```

The source distribution contains task definitions, runtime, documentation,
Makefile and tests. The wheel contains the installed runtime, Kinex launcher
and generation/image templates; repository commands also need a source checkout
or extracted source distribution (`--repo PATH`). Local tools, credentials,
companion checkouts and experiment outputs are excluded.

See [architecture and validation](docs/architecture.md) and
[task authoring](docs/task-authoring.md). CPU and offline-provider checks are
separate from container/GPU startup and paid-model evaluation.
