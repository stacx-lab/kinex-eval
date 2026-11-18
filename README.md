# RLE-Bench

RLE-Bench evaluates coding agents on RoboTwin manipulation tasks through
[Harbor](https://github.com/harbor-framework/harbor). It defines task protocols,
prepares agent workspaces and reports results. The companion
[rosbridge](https://github.com/stacx-lab/rosbridge) provider owns simulation, ROS
device interfaces and native task verdicts; [Kinex](https://github.com/stacx-lab/kinex)
agents use those devices directly. Optional workspace adapters such as
[programVLA](https://github.com/stacx-lab/programVLA) expose policies through
Kinex's native model devices.

| Family | Suite | Tasks | Control budget | Frequency |
|---|---|---:|---:|---:|
| [task01](tasks/task01/README.md) | RoboTwin 2.0, clean scenes | 50 | 400–1,700 | 25 Hz |
| [task02](tasks/task02/README.md) | RoboTwin 2.0 Hard, randomized scenes | 50 | 400–1,700 | 25 Hz |
| [task03](tasks/task03/README.md) | RoboTwin 2.0-Plus, eight configurations | 400 | 400–1,700 | 25 Hz |

Each task runs one episode with an eight-hour agent wall limit, stepped execution
and native stop on success. Manifests specify fixed seeds and per-task limits; see
[control budgets](docs/task-budgets.md) and [evaluation seeds](docs/task-seeds.md).
The [unified RoboTwin entry](docs/robotwin.md) selects Easy (task01), Hard (task02)
or Plus (task03) with `rlebench ... robotwin --suite ... --instructions rle|native`,
preserving each family's protocol and task IDs.

## Setup

Requires Linux, Python 3.12, uv, Pixi, Docker Compose and NVIDIA Container Toolkit.
Place the companion sources alongside this checkout as `../rosbridge` and
`../kinex`. Existing populated `third_party/rosbridge` copies or symlinks are reused;
Kinex is frozen for each prepared variant.

```sh
git clone https://github.com/stacx-lab/RLE-Bench-inhouse.git
cd RLE-Bench-inhouse
make install
source .venv/bin/activate
rlebench doctor --docker
rosbridge prepare robotwin --project ../rosbridge
make sim-robotwin
make task01
```

`make sim-robotwin` builds the RoboTwin simulator base shared by task01 and task02;
`make sim-robotwin-plus` builds task03's. See [rosbridge preparation](docs/rosbridge.md#prepare)
for assets, storage and GPU rendering. Preparation records source and image
identities. Rebuild the simulator after rosbridge source, dependency or asset
changes, and prepare task images after harness, agent or Kinex changes.
`make task01-assets` regenerates task files against existing compatible images.
See [execution and evidence](docs/architecture.md).

## Run

Set the selected endpoint's credentials, then choose an agent and model:

```sh
rlebench list robotwin --suite hard
rlebench run robotwin --suite hard -a kinex -m openai/MODEL --reasoning-effort high --device cuda:0 --dry-run
rlebench run task01 -a kinex -m openai/MODEL --reasoning-effort low --device cuda:0
rlebench run task01 -a codex -m openai/MODEL -e openai/api --device cuda:0
rlebench summarize jobs
```

Targets accept the `robotwin` entry, family names (their default `generated/taskNN-rosbridge`
preparation), prepared directories, generated task directories or individual Harbor tasks. Overlapping targets run each task once. GPU pools
(`--device cuda:0 cuda:1`) run one task per device. The default device is `cuda:0`.
`--dry-run` inspects configuration without launching containers or models.
`--name NAME` names the job and `-o PATH` selects its output directory. Extra Harbor
options follow `--`. See [agents and endpoints](docs/agents.md) for credentials,
model settings, request recovery and usage records.

## Configuration and results

Manifests under `tasks/taskNN/` define selection, episodes, seeds and budgets.
For a custom protocol, copy a manifest into `.local/` and pass `--config PATH` to
`prepare` or `generate`. `--ids ID ...` selects tasks; `prepare --out PATH` selects
an empty preparation directory. Regenerate tasks after configuration changes.
Without `--config`, regeneration uses the benchmark configuration frozen in the
preparation receipt. Changing a runtime extension requires a new prepared variant.

Results distinguish native success, evidence validity, agent execution, usage and
recording status. Owner evidence determines scores; a valid unsuccessful episode
remains a measured result. Default manifests enable spectator recording; set
`environment.recording: false` in a custom config to disable it. See
[evidence and storage](docs/architecture.md#evidence-and-storage).

## Cleanup

```sh
make task01-clean ARGS=--dry-run
make task01-clean
make sim-robotwin-clean
```

Cleanup removes owned generated outputs and images while preserving companion
sources, assets and job evidence. It refuses to force-delete images in use.
Simulator cleanup is separate from task cleanup and affects every family sharing
that base.

## Documentation

- [Unified RoboTwin entry](docs/robotwin.md): suites, instructions and Plus configurations.
- [Kinex with rosbridge](docs/rosbridge.md): preparation, ROS device interfaces and policy adapters.
- [Agents and endpoints](docs/agents.md): authentication, model settings and usage.
- [Control budgets](docs/task-budgets.md): limits, counting conventions and sources.
- [Evaluation seeds](docs/task-seeds.md): fixed seeds per family.
- [Execution and evidence](docs/architecture.md): lifecycle, verification and recordings.

For development, run `make test` and `make lint`. These check CPU contracts;
simulator boot and model-backed evaluations require separate runtime validation.
