# Architecture

Harbor schedules agents, enforces deadlines, and collects logs. RoboEnv owns
simulation and native verdicts. `rlebench2` connects them without importing
RoboEnv's Harbor or Kinex integrations.

## Images and tasks

All task families use `src/rlebench2/native_tasks/`: configuration and catalog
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
resources to `.kinex/workspace.yaml`, `.kinex/devices/`, `.kinex/tool/`,
`.kinex/skill/`, and `.kinex/memos/`. It removes the default references and runs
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
