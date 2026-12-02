# kinex-eval

kinex-eval evaluates coding agents on robotics tasks through
[Harbor](https://github.com/harbor-framework/harbor). It defines task protocols,
prepares agent workspaces and reports results.
[kinex-sim](https://github.com/stacx-lab/kinex-sim) provides simulation, ROS device
interfaces and native task verdicts. [Kinex](https://github.com/stacx-lab/kinex)
uses those interfaces through its ROS device profiles.

`main` is the active kinex-sim-only development branch. The complete earlier
task suites with RoboEnv and RoboBridge support are preserved on
[`legacy/full-suites`](https://github.com/stacx-lab/kinex-eval/tree/legacy/full-suites).

The standard suite contains **192 task definitions across five simulators**.
An additional [task06](tasks/task06/README.md) evaluates the 42 RoboDojo tasks
with OpenRUA settings: 252 independent episodes and native per-task budgets.
[task07](tasks/task07/README.md) runs task03's 50 RoboTwin tasks in upstream's
domain-randomized Hard configuration and [task08](tasks/task08/README.md) under
RoboTwin 2.0-Plus's eight perturbation configurations (400 tasks). Each of their runs
chooses the reviewed goals or the native instructions with
`kinex-eval run --instructions catalog|native`.

| Simulator | Tasks | Family | Control budget | Frequency |
|---|---:|---|---:|---:|
| RoboCasa | 50 | [task01](tasks/task01/README.md) | 450–4,350 | 20 Hz |
| LIBERO | 40 | [task02](tasks/task02/README.md) | 600 | 20 Hz |
| RoboTwin | 50 | [task03](tasks/task03/README.md) | 400–1,700 | 25 Hz |
| RoboDojo | 42 | [task04](tasks/task04/README.md) | 1,875 (unmaintained) | 25 Hz |
| BEHAVIOR | 10 | [task05](tasks/task05/README.md) | 5,868–39,091 | 30 Hz |

RoboCasa uses five independent episodes per task (seeds 0–4, 250 total). The
other standard families use one episode per task. Each has stepped execution and
an eight-hour agent wall limit. Manifests fix seeds; each task's control budget is
its kinex-sim catalog step limit, upstream's horizon. All catalog tasks are selected
by default. task04's uniform 1,875-step budget predates catalog limits; it is not
maintained and does not prepare.
See [control budgets](docs/task-budgets.md) and [evaluation seeds](docs/task-seeds.md).
Each task06 task runs six independent episodes on layouts sampled without
replacement across three seeds. Each episode has a three-hour limit and uses
RoboDojo's default arm and gripper goals. Before the first model call, the owner
resolves the short instruction and detailed scoring
criteria from the initialized layout. The [RoboDojo dashboard](https://huggingface.co/spaces/stacx-lab/kinex-benchmark-robodojo-robocasa)
identifies the evaluated model and protocol for each result series.

## Setup

Requires Linux, Python 3.12, uv, Pixi, Docker Compose and the NVIDIA Container
Toolkit. Place the companion checkouts beside this one:

```sh
mkdir kinex-workspace && cd kinex-workspace
git clone -b main https://github.com/stacx-lab/kinex.git
git clone https://github.com/stacx-lab/kinex-sim.git
git clone https://github.com/stacx-lab/kinex-eval.git
cd kinex-eval
make install            # .venv with kinex-eval and the sibling kinex-sim CLI
source .venv/bin/activate
kinex-eval doctor --docker
```

Select a kinex-sim checkout with the [benchmark runtime options and evidence exports](docs/kinex-sim.md#kinex-sim-runtime)
before preparing images. The RoboDojo results use a frozen checkout with local
evaluation patches. Prepare the simulator assets, then build the simulator and task images:

```sh
export KINEX_SIM_ASSET_ROOT=/data/kinex-sim-assets
kinex-sim prepare libero
make sim-libero         # kinex-eval prepare-sim task02
make task02             # kinex-eval prepare task02
```

Use `sim-robocasa`/`task01`, `sim-robotwin`/`task03` (and `task07`), `sim-robotwin-plus`/`task08`,
`sim-robodojo`/`task04` and
`sim-behavior`/`task05` for the other simulators. BEHAVIOR requires
`KINEX_SIM_BEHAVIOR_ACCEPT_LICENSE=YES`. `kinex-eval prepare TASK --ids ID ...`
generates a subset. Preparation records source and image identities; rebuild the
simulator after kinex-sim changes and the task images after Kinex or harness changes.
`make task02-assets` regenerates task files against existing compatible images.

## Run

Kinex reads its own OpenAI Codex subscription login; see
[agents and endpoints](docs/agents.md):

```sh
kinex-eval list task02
kinex-eval run task02 --ids libero/libero-10-01 -a kinex -m openai/MODEL -e openai/codex \
  --reasoning-effort high --service-tier default --device cuda:0 --dry-run
kinex-eval run task02 --ids libero/libero-10-01 -a kinex -m openai/MODEL -e openai/codex \
  --reasoning-effort high --service-tier default --device cuda:0 --name libero-10-01
kinex-eval summarize jobs
```

Targets accept family names, individual tasks such as `task02/01-libero-10-01`,
prepared directories, or directories of Harbor tasks. GPU pools
(`--device cuda:0 cuda:1`) run one task per device. `--dry-run` inspects the job
without launching containers or models. Extra Harbor options follow `--`.

## Configuration and results

Manifests under `tasks/taskNN/` define selection, episodes and seeds; kinex-sim's catalog defines budgets.
For a custom protocol, copy a manifest into `.local/` and pass `--config PATH` to
`prepare` or `generate`; `prepare --variant NAME` isolates its outputs. Without
`--config`, regeneration uses the configuration frozen in the preparation receipt.

Results distinguish native success, evidence validity, agent execution, usage and
recording status. Owner evidence determines scores; a valid unsuccessful episode
remains a measured result. Default manifests record owner-only spectator views;
set `environment.recording: false` to disable recording. See
[execution and evidence](docs/architecture.md).

## Cleanup

```sh
make task02-clean ARGS=--dry-run
make task02-clean
make sim-libero-clean
```

Cleanup removes owned generated outputs and images while preserving companion
sources, assets and job evidence. Simulator cleanup is separate from task cleanup.

## Documentation

- [Kinex with kinex-sim](docs/kinex-sim.md): runtime contract, preparation and evidence.
- [Agents and endpoints](docs/agents.md): authentication, model settings and usage.
- [Control budgets](docs/task-budgets.md): limits, counting conventions and sources.
- [Evaluation seeds](docs/task-seeds.md): fixed seeds and native initialization.
- [Execution and evidence](docs/architecture.md): lifecycle, verification and recordings.

For development with sibling checkouts, run
`KINEX_SIM_PROJECT=../kinex-sim KINEX_EVAL_TEST_KINEX=../kinex make test` and
`make lint`. These cover CPU contracts and package generation. Simulator boot
and model-backed evaluations require separate runtime validation.
