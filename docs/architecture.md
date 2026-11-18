# Execution and evidence

Harbor schedules agents, enforces deadlines and collects logs. rosbridge owns
simulation, its ROS device interfaces and native task verification. RLE-Bench
defines the evaluation protocol, prepares agent workspaces and reports results.

## Images and lifecycle

`prepare-sim` builds a self-contained rosbridge simulator image from the staged
`third_party/rosbridge` sources and their prepared assets, then exports the robot
catalog and task inventory. `prepare` reuses that base, builds the task owner and
agent images, then generates Harbor tasks under `generated/taskNN-VARIANT/`
(`rosbridge` by default). Content hashes identify build inputs. The runner
discovers generated `task.toml` files directly.

Prepared task packages record their source and image identities. Run
`rlebench prepare` again after updating rosbridge, Kinex or this harness so the
task and agent images use the selected versions; a changed rosbridge source also
requires `prepare-sim`. Existing packages retain the sources and images recorded
at preparation.

Each task has two Compose services: `main` runs the agent as UID 1000; `sim`
runs the owner coordinator. The shared volume separates public device exports
from root-only owner state. Only the root verifier can access the owner socket
and retained evidence. Agent files cannot determine scores.

For each episode the coordinator exports the task's Kinex workspace through
rosbridge, signs DDS permissions for its public devices, and launches the world
with the manifest's seed, step limit and native stop on success. The owner checks
the initialized episode, task configuration and budget before the agent starts.
Clients cannot reset or restore the world; each episode starts a fresh world and
conversation.

## Public workspaces

The public episode directory contains `.kinex/workspace.yaml`, `.kinex/devices/`
with each device's ROS profile, `harness.md` and the resolved `instruction.json`.
Common setup supplies `instruction.md` and `tools/`, `skills/` and `memos/`
directories; Kinex receives them as `.kinex/tools/`, `.kinex/skills/` and
`.kinex/memos/`. Device profiles refresh before each episode; learned resources
persist. Owner observations, hidden seeds and verifier code are not agent inputs.

## Evidence and storage

The verifier reads rosbridge's private native outcome, initialization record and
terminal judgment. It checks task, seed, budget and clock consistency and rejects
resets or multiple native episodes. Reports keep native success, evidence validity
and agent execution status separate. Provider errors do not establish a physical
cause.

Spectator views are recorded at 10 Hz under `episode/evidence/recording/` in
`verifier/evidence.tar.gz`, with rosbridge's `recording.json`. Finalized video is
not proof of lossless capture; native frame and drop counters remain
authoritative. Native results are saved before export. Export has a separate
five-minute limit, retains partial archives and records failures in
`verifier/artifacts.json`. Worker caches, application data and temporary files
are excluded from evidence archives. Agent sessions and usage are retained
separately. The verifier saves tools, skills and memos in each episode's
`workspace.tar.gz`, with per-file hashes in `workspace.json`.

Companion sources and assets persist in `third_party/`; simulator outputs live
in `.local/simulators/`, task builds in `.local/prepared/`, and evidence in `jobs/`.
Ownership records restrict cleanup to generated outputs and labeled images.
