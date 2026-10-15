# RLE-Bench

Robotics tasks for coding agents, run through Harbor. RoboEnv owns simulation
and native verdicts; `rlebench2` owns task protocols, workspaces, and reporting.

RLE-Bench includes **164 tasks across six simulator families**, with one
fresh episode per task and an eight-hour agent wall limit. Manifests specify
seeds and initialization selectors; the default seed is 0 with explicit per-task
exceptions. All catalog tasks are selected by default.
See [fixed evaluation seeds](docs/task-seeds.md) for the complete LIBERO,
RoboTwin and RoboDojo seed policy for both RoboEnv and RoboBridge.

| Family | Tasks | Control budget (control steps) | Control frequency |
|---|---:|---:|---:|
| [RoboCasa](tasks/task01/README.md) | 10 | 6,000 | 20 Hz |
| [LIBERO](tasks/task02/README.md) | 40 | 600 | 20 Hz |
| [RoboTwin](tasks/task03/README.md) | 50 | 400–1,700 | 25 Hz |
| [RoboDojo](tasks/task04/README.md) | 42 | 1,875 | 25 Hz |
| [BEHAVIOR](tasks/task05/README.md) | 10 | 5,867–39,090 | 30 Hz |
| [SIMPLE G1](tasks/task06/README.md) | 12 | 3,750 | 50 Hz |

A **control step** is one counted advance of simulation at the listed control
frequency. **LIBERO and RoboTwin follow the original benchmark budget values**:
600 for LIBERO and the per-task limits for RoboTwin. LIBERO also uses five
initialization control steps, giving a total runtime limit of 605. RoboTwin
applies these limits with RoboEnv's control-step accounting; native policy
actions can span a different duration.
See [control budgets](docs/task-budgets.md) for the protocol and sources.

Task08–10 add **132 native-interface tasks** through RoboBridge, using the same
shared harness and task02–04 goals and budgets: LIBERO (40), RoboTwin (50), and RoboDojo
(42). They expose camera/proprioception observations, joint-target (RoboTwin,
RoboDojo) or OSC (LIBERO) actions, and calibration through the SDK/CLI.
Their distinct version is `0.10.4-robobridge`; see [native integration](docs/robobridge.md).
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

Use the RoboEnv v1.0.0 and Kinex v1.0.0 companion sources. Preparation records
the sources and images used for each task. See
[execution and evidence](docs/architecture.md) for the runtime and device contracts.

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
model settings and session records.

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

All manifests enable owner recording: RoboEnv uses spectator cameras; RoboBridge
retains native camera frames after reset and each control step and adds independent
720-high spectator views for LIBERO and RoboTwin. RoboDojo saves only its native
camera frames. All use the single `--record` switch; spectator images never replace
agent observations. Original MP4s,
recording manifests and frame mappings are archived in `verifier/evidence.tar.gz`.
RoboBridge v4 streams RGB directly to MP4 without per-frame PNGs. Named
`.partial.mp4` fragments and `encoder.log` are retained for failure diagnosis;
raw buffers and temporary files are excluded. Partial videos never count as complete.
`verifier/artifacts.json` reports recording/export failures separately from native
scores. Set `environment.recording: false` in an explicit config to disable it.
See [evidence and storage](docs/architecture.md#evidence-and-storage).

## Documentation

- [Agents and endpoints](docs/agents.md): credentials, model settings and request recovery.
- [Control budgets](docs/task-budgets.md): limits, counting conventions and sources.
- [Execution and evidence](docs/architecture.md): task lifecycle, verification and recordings.
