# Execution and evidence

Harbor schedules agents, enforces deadlines and collects logs. Kinex-Sim owns
simulation, its public ROS device interfaces and native task verification.
Kinex-Eval defines the evaluation protocol, prepares agent workspaces and reports
results.

## Images and lifecycle

`prepare-sim` builds a self-contained Kinex-Sim simulator image and exports its
task inventory and robot catalog. `prepare` uses it, builds the task owner and
agent images, then generates Harbor tasks under `generated/taskNN/`. Both build from
the Kinex and Kinex-Sim checkouts as they are, every time; nothing is reused by
content hash, and each build replaces the previous one. The runner discovers
generated `task.toml` files directly.

Prepared task packages record the Git revision of each source and the images they
use. Run `kinex-eval prepare-sim` after updating Kinex-Sim, and `kinex-eval prepare`
after updating Kinex, Kinex-Sim or the harness.

Each task has two Compose services: `main` runs the agent as UID 1000; `sim`
runs the owner coordinator. The shared volume separates public device exports
from root-only owner state. Only the root verifier can access the owner socket
and retained evidence. Agent files cannot determine scores.

The coordinator launches one Kinex-Sim run per episode with the episode's task,
seed, native budget and stop-on-success. Agents cannot reset the world, read owner
parameters or subscribe to spectator views. Each episode starts a fresh run and
conversation.

## Public workspaces

Kinex-Sim's robot catalog provides the device profiles and robot specification;
the coordinator removes reset operations before export. Kinex receives them in
`.kinex/devices/` and `.kinex/workspace.yaml`. The manifest controls whether
tools, skills and memos persist. Task01 and task04 start each episode with a
fresh workspace and conversation. Every family's `instruction.md` is the task
goal followed by one paragraph of the shared [episode template](../src/kinex_eval/task_harness/templates/episode-instruction.md):
`world.now()` reports the time used and allowed, the episode runs until a reply
says it ended, and the paragraph says what the final response does. It is the
whole prompt, so `harness.md` stays empty; Kinex's device profiles describe the
robot. Owner observations, hidden seeds and verifier code stay in the private
run directory.

## Evidence and storage

The verifier checks the private initialization and terminal records described in
[Kinex with Kinex-Sim](kinex-sim.md#protocol-and-evidence). Reports keep native
success, evidence validity and agent execution status separate. Provider errors do
not establish a physical cause.

Spectator recordings are retained as Kinex-Sim's `recording.json` and per-view MP4
segments under `episode/evidence/recording/` in `verifier/evidence.tar.gz`. Finalized
video is not proof of lossless capture; encoder drop counters remain visible.
Native results are saved before export. Export has a separate five-minute limit,
retains partial archives and records failures in `verifier/artifacts.json`.
Worker caches, application data and temporary files are excluded from evidence
archives. Agent sessions and usage are retained separately. The verifier saves
the workspace inputs, tools, skills, memos and Kinex-Sim's shipped library and
programs in each episode's `workspace.tar.gz`. `workspace.json` gives each file's
hash and origin: `shipped` if it still matches what the episode's owner export
shipped, `input` for generated inputs, and `agent` for anything the agent wrote or
changed; `shipped` and `learned` list the first and last.

`third_party/kinex-sim` links to the Kinex-Sim checkout; simulator outputs live in
`.local/simulators/`, task builds in `.local/prepared/`, and evidence in `jobs/`.
Ownership records restrict cleanup to generated outputs and labeled images.
