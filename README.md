# RLE-Bench

RLE-Bench evaluates coding agents on robotics tasks through
[Harbor](https://github.com/harbor-framework/harbor). It defines task protocols,
prepares agent workspaces and reports results. [RoboEnv](https://github.com/stacx-lab/RoboEnv)
and [RoboBridge](https://github.com/stacx-lab/robobridge) provide simulation,
control interfaces and native task verdicts.
The optional [rosbridge provider](docs/rosbridge.md) exposes task02–04 through
Kinex's ROS interfaces. It also supports [RoboTwin 2.0-Plus](tasks/task12/README.md)
with 400 task/configuration entries. Optional workspace adapters such as
[programVLA](https://github.com/stacx-lab/programVLA) expose policies through
Kinex's native model devices.

The benchmark contains **184 task definitions across seven simulators** through
RoboEnv, including 20 Booster T2 tasks.
LIBERO, RoboTwin and RoboDojo also have **132 RoboBridge task entries**
with native sensor and action interfaces.

| Simulator | Tasks per provider | RoboEnv family | RoboBridge family | Control budget | Frequency |
|---|---:|---|---|---:|---:|
| RoboCasa | 10 | [task01](tasks/task01/README.md) | — | 6,000 | 20 Hz |
| LIBERO | 40 | [task02](tasks/task02/README.md) | [task08](tasks/task08/README.md) | 600 | 20 Hz |
| RoboTwin | 50 | [task03](tasks/task03/README.md) | [task09](tasks/task09/README.md) | 400–1,700 | 25 Hz |
| RoboDojo | 42 | [task04](tasks/task04/README.md) | [task10](tasks/task10/README.md) | 1,875 | 25 Hz |
| BEHAVIOR | 10 | [task05](tasks/task05/README.md) | — | 5,867–39,090 | 30 Hz |
| SIMPLE G1 | 12 | [task06](tasks/task06/README.md) | — | 3,750 | 50 Hz |
| Booster T2 | 20 | [task11](tasks/task11/README.md) | — | Realtime; optional 18,000 stepped | 50 Hz |

Task11 uses three fresh episodes per task (seeds 0, 1 and 2), each with a one-hour
wall limit and realtime execution by default. Other families use one episode per
task with an eight-hour wall limit. All catalog
tasks are selected by default. Manifests specify fixed seeds and initialization
selectors; three RoboTwin tasks use different seeds by provider. LIBERO through
RoboEnv adds five initialization steps to its 600-action budget. See
[control budgets](docs/task-budgets.md) and [evaluation seeds](docs/task-seeds.md)
for counting conventions and protocol sources.

## Setup

Requires Linux, Python 3.12, uv, Docker Compose and NVIDIA Container Toolkit for
GPU simulators. Place the companion sources alongside this checkout as
`../RoboEnv`, `../robobridge` and `../kinex`. Use RoboEnv v1.0.0, Kinex v1.0.0 and
a RoboBridge runtime supporting recording v4. Existing populated `third_party/`
copies or symlinks are reused.

Kinex builds with ROS device profiles are paired with the rosbridge provider.
RoboEnv's driver-based profiles target the earlier Kinex interface;
they are not interchangeable with the ROS profiles. Follow the
[rosbridge setup](docs/rosbridge.md#prepare) for the current programmable VLA stack.

```sh
git clone https://github.com/stacx-lab/RLE-Bench-inhouse.git
cd RLE-Bench-inhouse
make install
source .venv/bin/activate
rlebench doctor --docker
make sim-libero
make task02
```

Prepare the selected simulator's required assets before building its image.
Each family provides `sim-*`, `taskNN` and `taskNN-assets` targets. For RoboBridge
LIBERO, use `make sim-native-libero` and `make task08`; RoboTwin and RoboDojo have
matching `sim-native-robotwin`/`task09` and `sim-native-robodojo`/`task10` targets.
See [RoboBridge preparation](docs/robobridge.md#preparation) for native families.

Preparation records source and image identities. Rebuild the simulator after
native runtime, dependency or asset changes, and prepare task images after SDK,
agent or harness changes. `make task02-assets` regenerates task files against
existing compatible images. See [execution and evidence](docs/architecture.md).

## Run

Set the selected endpoint's credentials, then choose an agent and model:

```sh
rlebench list task02
rlebench run task02 -a kinex -m openai/MODEL --reasoning-effort low --service-tier default --dry-run
rlebench run task02 -a kinex -m openai/MODEL --reasoning-effort low --service-tier default --device cuda:0
rlebench run task08 -a codex -m openai/MODEL -e openai/api --device cuda:0
rlebench run task08 -a cc -m anthropic/MODEL --device cuda:0
rlebench summarize jobs
```

Prepare task08 before using its examples. Targets accept family names, individual
tasks such as `task02/01-libero-10-01`, prepared directories, or directories of
Harbor tasks. Overlapping targets run each task once. GPU pools
(`--device cuda:0 cuda:1`) run one task per device; `--jobs N` controls concurrency
for CPU-compatible tasks. The default device is `cuda:0`.

`--dry-run` inspects configuration without launching containers or models.
`--name NAME` names the job and `-o PATH` selects its output directory. Extra Harbor
options follow `--`. See [agents and endpoints](docs/agents.md) for credentials,
model settings, request recovery and usage records.

## Configuration and results

Manifests under `tasks/taskNN/` define selection, episodes, seeds and budgets.
For a custom protocol, copy a manifest into `.local/` and pass `--config PATH` to
`prepare` or `generate`. LIBERO requires matching initial-state indices.
`--ids ID ...` selects tasks; `prepare --out PATH` selects an empty preparation
directory. Regenerate tasks after configuration changes.
Without `--config`, regeneration uses the benchmark configuration frozen in the
preparation receipt. Changing a runtime extension requires a new prepared variant.

Results distinguish native success, evidence validity, agent execution, usage and
recording status. Owner evidence determines scores; a valid unsuccessful episode
remains a measured result. All default manifests enable recording. RoboEnv saves
spectator views; RoboBridge saves native cameras and owner-only spectator views
for all three backends. Set `environment.recording: false` in a custom config to
disable recording. See [evidence and storage](docs/architecture.md#evidence-and-storage)
for artifact locations and completeness checks.

## Cleanup

```sh
make task02-clean ARGS=--dry-run
make task02-clean
make sim-libero-clean
```

Cleanup removes owned generated outputs and images while preserving companion
sources, assets and job evidence. It refuses to force-delete images in use.
Simulator cleanup is separate from task cleanup.

## Documentation

- [Agents and endpoints](docs/agents.md): authentication, model settings and usage.
- [Control budgets](docs/task-budgets.md): limits, counting conventions and sources.
- [Evaluation seeds](docs/task-seeds.md): fixed seeds and provider differences.
- [Execution and evidence](docs/architecture.md): lifecycle, verification and recordings.
- [RoboBridge families](docs/robobridge.md): native control setup and evidence.
- [Kinex with rosbridge](docs/rosbridge.md): ROS device interfaces and optional policy adapters for task02–04 and task12.

For development, run `make test` and `make lint`. These check CPU contracts;
simulator boot and model-backed evaluations require separate runtime validation.
