# Kinex-Eval

**Reproducible evaluation of Kinex on public robotics benchmarks.** Kinex-Eval runs
[Kinex](https://github.com/stacx-lab/kinex), the robotics harness for coding agents, on the simulators of
[Kinex-Sim](https://github.com/stacx-lab/kinex-sim) through [Harbor](https://github.com/harbor-framework/harbor),
and reports every episode by the benchmark's own verdict.

[![Release v1.2.0](https://img.shields.io/badge/release-v1.2.0-blue)](https://github.com/stacx-lab/kinex-eval/releases/tag/v1.2.0)
![Linux x86-64](https://img.shields.io/badge/platform-Linux%20x86--64-lightgrey)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)

- **Native verdicts.** Each simulator's upstream evaluator scores the episode, out of the agent's sight.
  Files the agent writes never determine a score.
- **Isolated episodes.** Every episode starts from fresh containers, a fresh Kinex session and workspace.
  Signed ROS 2 permissions give the agent only public device operations, never resets, hidden state or the
  spectator views.
- **Pinned protocols.** Manifests fix each benchmark's tasks, seeds and layouts and its wall limits; step limits
  are Kinex-Sim's catalog limits, upstream's own horizons. Preparation records each source's revision and the images it built.
- **Complete evidence.** Results keep native success, evidence validity, agent execution, token usage,
  API-equivalent cost and recordings apart, together with the Kinex session and its trace.

Results are published in the [Kinex Benchmark](https://huggingface.co/spaces/stacx-lab/kinex-benchmark).

## How it fits together

| Repository | Role |
| --- | --- |
| [Kinex](https://github.com/stacx-lab/kinex) | The agent: model loop, device tools and Python programs |
| [Kinex-Sim](https://github.com/stacx-lab/kinex-sim) | Simulators as ROS 2 graphs: devices, step limits and native verdicts |
| Kinex-Eval | Protocols, Harbor tasks, isolation, verification and reports |

Keep Kinex-Eval and Kinex-Sim loosely coupled through the
[public Kinex-Sim API](docs/kinex-sim.md#integration-boundary). Changes behind that API,
including new device configurations and workspace libraries, should require no Kinex-Eval
code changes. Kinex-Sim selects its own default and resolves any `--sim-config NAME`.

Kinex-Eval pins no Kinex or Kinex-Sim version and hashes none of their code: it builds from the checkouts beside it
as they are and records each one's Git revision. `prepare-sim` builds a simulator image from the Kinex-Sim checkout. `prepare` freezes the
Kinex checkout into the agent image and generates one Harbor task per episode. During `run`, an owner container launches the Kinex-Sim
task and exports its device profiles, Kinex works through them in the agent container, and the verifier reads
the native verdict from the owner's evidence. `summarize` joins verdicts, usage and cost into a report.

## Benchmarks

| Family | Simulator | Tasks | Episodes | Control budget | Frequency |
| --- | --- | ---: | ---: | ---: | ---: |
| [task01](tasks/task01/README.md) | RoboCasa | 50 | 2,500 (seeds 1000–1049) | 450–4,350 | 20 Hz |
| [task02](tasks/task02/README.md) | LIBERO | 40 | 40 | 600 | 20 Hz |
| [task03](tasks/task03/README.md) | RoboTwin 2.0 | 50 | 50 | 400–1,700 (Hard plan: 600–2,550) | 25 Hz |
| [task04](tasks/task04/README.md) | RoboDojo | 42 | 2,100 (50 layouts each) | 200–1,900 | 25 Hz |
| [task05](tasks/task05/README.md) | BEHAVIOR | 10 | 10 | 5,868–39,091 | 30 Hz |
| [task06](tasks/task06/README.md) | HandsOn | 66 | 660 (zero-shot default) | 222–7,200 | 30 Hz |

This branch adds two RoboTwin families that upstream's main does not carry:
[task07](tasks/task07/README.md) runs the 50 tasks of task03's Hard plan (600–2,550 steps), and
[task08](tasks/task08/README.md) runs task03's tasks under RoboTwin 2.0-Plus's eight perturbation configurations
(400 tasks, 400–1,700 steps). Each of their runs chooses the reviewed goals or the native instructions with
`kinex-eval run --instructions catalog|native`, and both families are
[closed-book](docs/kinex-sim.md#closed-book-families). A
[runtime extension](docs/kinex-sim.md#runtime-extensions) can add model devices to a family's episodes, as
[Programmable Sys 1](tasks/task07/README.md#programmable-sys-1) does. The branch goes with Kinex-Sim's branch of
the same name, `programmable-sys1`, which adds RoboTwin 2.0-Plus.

Episodes run stepped: the world advances only while the agent waits on it, so thinking costs no simulation time.
Agents have eight hours of wall time per episode, three for RoboDojo. See
[control budgets](docs/task-budgets.md) and [evaluation seeds](docs/task-seeds.md).

## Requirements

- Linux x86-64 with an NVIDIA GPU; RoboDojo, BEHAVIOR and HandsOn need one that Isaac Sim 5.1 supports
- Python 3.12, [uv](https://docs.astral.sh/uv/) and [Pixi](https://pixi.sh)
- Docker with Compose and the NVIDIA Container Toolkit
- Simulator assets, prepared by Kinex-Sim: up to tens of gigabytes per simulator

## Installation

Check out the three repositories side by side. To reproduce a run, check out the Kinex and Kinex-Sim revisions its
preparation records.

```bash
mkdir kinex-workspace && cd kinex-workspace
git clone https://github.com/stacx-lab/kinex.git
git clone --branch programmable-sys1 https://github.com/stacx-lab/kinex-sim.git
git clone --branch programmable-sys1 https://github.com/stacx-lab/kinex-eval.git
cd kinex-eval
make install                     # .venv with kinex-eval and the sibling kinex-sim CLI
source .venv/bin/activate
kinex-eval doctor --docker
```

## Quick start

Kinex-Sim keeps assets in its own checkout under `.runtime/assets/<simulator>`.
If LIBERO's assets are already prepared, skip the first command. The simulator container
mounts this directory read-only during preparation and evaluation. Keep it available
at the same path on the Docker host. See [external assets](docs/kinex-sim.md#prepare)
for custom paths and rebuilding existing tasks.

```bash
kinex-sim prepare libero --project ../kinex-sim
make sim-libero                  # kinex-eval prepare-sim task02
make task02                      # kinex-eval prepare task02
kinex-eval run task02 --ids libero/libero-10-01 -m openai/MODEL -e openai/codex \
  --reasoning-effort high --device cuda:0 --dry-run
kinex-eval run task02 --ids libero/libero-10-01 -m openai/MODEL -e openai/codex \
  --reasoning-effort high --device cuda:0 --name libero-10-01
kinex-eval summarize jobs
```

`-e openai/codex` uses Kinex's own OpenAI Codex login (run `kinex`, then `/login`); API keys and other providers
are described in [models and endpoints](docs/models.md). `--dry-run` shows the Harbor job without starting
containers or models. Targets accept family names, single tasks such as `task02/01-libero-10-01`, prepared
directories or directories of Harbor tasks. `--device cuda:0 cuda:1` spreads episodes over a GPU pool, and
`--sim-config NAME` runs another Kinex-Sim configuration, such as a tool and skill library
([Kinex-Sim options](docs/kinex-sim.md#kinex-sim-options)).

[HandsOn](tasks/task06/README.md) bundles its assets. Run `make sim-handson` and `make task06` directly.
[RoboTwin](tasks/task03/README.md) also runs its tasks in upstream's domain-randomized Hard configuration:
`make task03 ARGS="--config tasks/task03/hard.yaml --variant hard"`.
The other families follow the same steps with `sim-robocasa`/`task01`, `sim-robotwin`/`task03` (and `task07`),
`sim-robotwin-plus`/`task08`, `sim-robodojo`/`task04` and `sim-behavior`/`task05`; BEHAVIOR also requires
`KINEX_SIM_BEHAVIOR_ACCEPT_LICENSE=YES`. Both steps build from the checkouts as they are, every time: after
updating Kinex-Sim run `prepare-sim` and then `prepare`; after updating Kinex or Kinex-Eval, `prepare`.

## Commands

| Command | Use |
| --- | --- |
| `kinex-eval prepare-sim FAMILY` | Build a family's simulator image from Kinex-Sim |
| `kinex-eval prepare FAMILY` | Freeze Kinex, build the task and agent images and generate Harbor tasks |
| `kinex-eval generate FAMILY --prepared PATH` | Regenerate tasks against prepared images |
| `kinex-eval list [FAMILY]` | Show a family's protocol and tasks, or list the families |
| `kinex-eval run TARGET... -m PROVIDER/MODEL` | Run Kinex on tasks through Harbor |
| `kinex-eval summarize JOBS` | Write `summary.json` and `report.md` for a jobs directory |
| `kinex-eval clean FAMILY`, `clean-sim FAMILY` | Remove generated tasks and images, or a simulator image |
| `kinex-eval doctor` | Report installed versions and tools |

`prepare --ids ID...` generates a subset and `prepare --variant NAME` isolates a prepared copy. For a custom
protocol, copy a manifest under `.local/` and pass `--config PATH` to `prepare` or `generate`. Cleanup removes only
outputs and images that Kinex-Eval owns; companion sources, assets and job evidence stay.

## Documentation

- [Models and endpoints](docs/models.md): authentication, model settings, retries and usage
- [Kinex with Kinex-Sim](docs/kinex-sim.md): runtime contract, preparation, options and evidence
- [Execution and evidence](docs/architecture.md): images, lifecycle, verification and recordings
- [Control budgets](docs/task-budgets.md): step limits, counting conventions and sources
- [Evaluation seeds](docs/task-seeds.md): fixed seeds and native initialization
- Families: [RoboCasa](tasks/task01/README.md), [LIBERO](tasks/task02/README.md),
  [RoboTwin](tasks/task03/README.md), [RoboDojo](tasks/task04/README.md), [BEHAVIOR](tasks/task05/README.md),
  [HandsOn](tasks/task06/README.md), [RoboTwin Hard](tasks/task07/README.md),
  [RoboTwin 2.0-Plus](tasks/task08/README.md)

## Contributing

Issues and pull requests are welcome; read [AGENTS.md](AGENTS.md) first. With the sibling checkouts, run the
CPU tests and lint:

```bash
KINEX_SIM_PROJECT=../kinex-sim KINEX_EVAL_TEST_KINEX=../kinex make test
make lint
```

`KINEX_EVAL_TEST_KINEX` points at a built Kinex checkout (`npm ci && npm run build`) for the adapter tests.
These checks cover protocols, generation and accounting; simulator boot and model-backed runs need a native
validation run.

## Acknowledgements

Kinex-Eval runs the benchmarks of the RoboCasa, LIBERO, RoboTwin, RoboDojo, BEHAVIOR and HandsOn teams through Kinex-Sim,
uses reviewed task instructions from [BenchMend](https://tianqi-zh.github.io/BenchMend/), and schedules episodes
with [Harbor](https://github.com/harbor-framework/harbor). Thanks to their authors and maintainers.

## License

Kinex-Eval is licensed under the [Apache License, Version 2.0](LICENSE) and provided "AS IS", without
warranties. Third-party components retain their own licenses; see the
[third-party notices](THIRD_PARTY_NOTICES.txt).

The simulators, their assets and the models are not part of this repository: Kinex-Sim prepares each simulator
under its own license and terms, and model requests are subject to the provider's terms.
