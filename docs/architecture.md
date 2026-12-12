# Execution and evidence

Harbor schedules agents, enforces deadlines and collects logs. Kinex-Sim owns
simulation, its public ROS device interfaces and native task verification.
Kinex-Eval defines the evaluation protocol, prepares agent workspaces and reports
results.

## Images and lifecycle

`prepare-sim` builds a self-contained Kinex-Sim simulator image and exports its
task inventory and robot catalog. `prepare` reuses it, builds the task owner and
agent images, then generates Harbor tasks under `generated/taskNN/`. Content hashes
identify build inputs. The runner discovers generated `task.toml` files directly.

Prepared task packages record their source and image identities. Run
`kinex-eval prepare` again after updating Kinex or the harness so the task and agent
images use the selected versions. Existing packages retain the sources and images
recorded at preparation.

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
fresh workspace and conversation. The task04 instruction combines the native
short and detailed text with its execution rules in `instruction.md`, leaving
`harness.md` empty. Owner observations, hidden seeds and verifier code stay
in the private run directory.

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
