# RLE-Bench

Robotics tasks for coding agents, run through Harbor. RoboEnv owns simulation
and native verdicts; `rlebench2` owns task protocols, workspaces, and reporting.

## Setup

Requires Linux, Python 3.12, uv, Docker Compose, and NVIDIA Container Toolkit
for RoboCasa and LIBERO. Companion sources default to `../harness/RoboEnv` and
`../harness/kinex`; populated `third_party/` copies or symlinks are reused.

```sh
make install
source .venv/bin/activate
rlebench doctor --docker
make sim-robocasa  # Build simulator and assets explicitly.
make task01       # Build task/agent images and generate Harbor tasks.
```

Rebuild the simulator after native runtime, dependency, or asset changes.
Task, SDK, and agent changes only need `make task01`. To regenerate task files
using existing images: `make task01-assets`.

## Run

The run interface follows `../RLE-Bench`: `-a` selects the agent, `-m` the model,
and `-e` its endpoint and credentials. Export the corresponding API key first.

```sh
rlebench list task01
rlebench run task01 -a cc -m anthropic/MODEL --device cuda:0
rlebench run task01 -a codex -m openai/MODEL -e openai/api --device cuda:0
rlebench run task01 -a kinex -m openai/MODEL --device cuda:0
rlebench run task01/01-open-fridge -a cc -m kimi/MODEL -e kimi/kimi-code
rlebench run task01 -a agy -m google/MODEL --device cuda:0 cuda:1 -o jobs
rlebench summarize jobs
```

Targets can be family names, individual tasks, prepared directories, or paths
containing Harbor tasks. Multiple targets are accepted; overlapping tasks run
once. GPU pools run one task at a time per device. `--jobs N` controls CPU
concurrency for CPU-compatible tasks; RoboCasa needs a GPU. The default device
is `cuda:0`; `--gpu N` remains an alias.

Use `--dry-run` to inspect configuration without launching containers or models.
`--name NAME` names the job. Extra Harbor options follow `--`, for example
`-- --ak reasoning_effort=high`. Episodes always start with fresh conversations.
See [agents and endpoints](docs/agents.md) for credentials and custom servers.

## Prepare and clean

`prepare --ids ID ...` selects a subset; `--config PATH` overrides the family
protocol. `--out PATH` selects an empty preparation directory.

```sh
make task01-clean ARGS=--dry-run
make task01-clean       # Remove generated tasks and task/agent images.
make sim-robocasa-clean # Separately remove the simulator base.
```

Cleanup preserves companion sources, downloaded assets, and job evidence.
It removes only owned outputs and never forces deletion of images in use.

## Development

- `src/rlebench2/`: shared CLI, adapters, image/workspace setup, and reporting.
- `tasks/task01/`: RoboCasa definitions, protocol, generation, and private verifier.
- `tasks/task02/`: five curated LIBERO Long subtasks and official initial-state protocol.
- `.agents/skills/add-rlebench-task/`: simulator/subtask authoring skill and scaffold helper.
- `third_party/`: companion sources and persistent assets.
- `generated/taskNN/`: generated Harbor packages, ignored by Git.
- `.local/`: preparation outputs; `jobs/`: execution evidence.

Run `make test` and `make lint`. GPU and model evaluations are separate checks.
See [Task 01](tasks/task01/README.md), [architecture](docs/architecture.md),
[task authoring](docs/task-authoring.md), and [validation](docs/validation.md).

For LIBERO Long, see [Task 02](tasks/task02/README.md): `make sim-libero`, then
`make task02`. These prepare images and tasks without launching evaluation.
Use the [task integration skill](.agents/skills/add-rlebench-task/SKILL.md) to add
a family from an existing simulator recipe and ordered native task IDs.
