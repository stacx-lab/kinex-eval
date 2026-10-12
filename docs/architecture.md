# Architecture

Harbor schedules agents, enforces deadlines, and collects logs. RoboEnv owns
simulation and native verdicts. `rlebench2` connects them without importing
RoboEnv's Harbor or Kinex integrations.

## Source layout

| Module | Responsibility |
|---|---|
| `agent_adapters/kinex/adapter.py`, `agent_adapters/grok.py` | Connect external coding agents to Harbor |
| `agent_adapters/kinex/` | Kinex authentication, prompt/workspace projection, launcher, and session export |
| `agent_adapters/image.py`, `agent_adapters/Dockerfile` | Build the shared agent image |
| `agent_adapters/instructions.py`, `workspace.py` | Public device guidance and common agent workspace setup |
| `family_loader.py` | Discover and import authored `tasks/taskNN/build.py` hooks |
| `task_harness/benchmark_config.py`, `task_harness/family_hooks.py` | Validate benchmark protocols and prepare task catalogs |
| `task_harness/generation.py` | Render Harbor task packages and their episode instructions |
| `task_harness/images.py`, `task_harness/templates/` | Simulator/task-owner image recipes and generation templates |
| `task_harness/coordinator.py`, `task_harness/verifier.py` | Own episode lifecycle and validate native evidence |
| `prepare.py`, `runner.py`, `report.py` | Prepare artifacts, launch Harbor jobs, and summarize results |

The Python package remains `rlebench2`, the CLI remains `rlebench`, and authored
task IDs remain stable. The source package layout does not rename historical
jobs or evidence files.

## Images and tasks

All task families use `src/rlebench2/task_harness/`: configuration and catalog
validation, Harbor generation, image preparation, episode coordination and
verification each have one implementation. `backends.py` declares the small
metadata, initialization selector and native evidence differences. Family folders retain their manifest,
curated catalog, build entry point and README. Simulator control and predicates
remain in RoboEnv; the shared layer does not create another agent or world loop.

The benchmark wheel carries the coordinator, verifier and templates. Owner
modules are root-only in the agent image. Updating shared runtime code rebuilds
both images that consume that wheel; simulator recipe changes invalidate the
base through explicit `simulator_inputs`. Generated packages invoke the installed
modules rather than copying family-specific harnesses.
Task-image deployment receipts declare the shared runtime schema. Generating
against an older receipt fails with an instruction to rerun `rlebench prepare`;
frozen historical tasks and images retain their original runtime.

The current marker is `rlebench/task-harness/3`. The module-path migration requires
fresh task-owner and agent images: run `rlebench prepare taskNN` before generating
or running new tasks. `generate` rejects receipts for `rlebench/native-tasks/2`;
regenerating task files alone cannot update the modules installed in old images.
Historical task packages continue to use their matching frozen source and images.

`prepare-sim` builds the simulator and exports its public catalog. `prepare`
reuses that base, builds the task owner layer and shared agent image, then
renders Harbor task directories under `generated/taskNN/`, separate from authored
files in `tasks/taskNN/`. Family and subtask aliases such as `task01` and
`task01/01-load-condiments-in-fridge` resolve to these generated packages.
Source hashes cache image builds; generated
tasks have no separate index or checksum validation. The runner discovers
`task.toml` files directly.

Each task has two Compose services: `main` runs the agent as UID 1000; `sim`
runs the owner coordinator. Their shared volume contains public device exports
and a root-only private tree. Only the root verifier can use the owner socket
and retained evidence. Agent-authored files never determine simulation scores.

## Workspaces

Common setup copies `instruction.md` and a self-contained `harness.md`, and
creates `tools/`, `skills/`, and `memos/`. Every harness gets the same public facts.

`-a kinex` selects the Kinex adapter, whose hook converts the instruction and
resources to `.kinex/workspace.yaml`, `.kinex/devices/`, `.kinex/tools/`,
`.kinex/skills/`, and `.kinex/memos/`. It removes the default references and runs
again before each episode because Harbor uploads step files after agent setup.
Device connections refresh; learned resources persist. Common setup never
selects or detects an agent.

## Lifecycle and storage

Each episode starts a fresh service and conversation. The verifier finalizes
the previous world, validates owner evidence, and advances the protocol.
`status` reports state/budget; only `stop` returns the final judgment.

Companion sources and assets persist in `third_party/`. Simulator outputs live
in `.local/simulators/`; task builds in `.local/prepared/`; evidence in `jobs/`.
Ownership records limit cleanup to generated outputs and labeled images.
Task cleanup preserves the simulator; simulator cleanup is explicit.
