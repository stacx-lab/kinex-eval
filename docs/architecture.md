# Execution and evidence

Harbor schedules agents, enforces deadlines and collects logs. Kinex-Sim owns
simulation, its public ROS device interfaces and native task verification.
Kinex-Eval defines the evaluation protocol, prepares agent workspaces and reports
results.

## Images and lifecycle

Each family curates task IDs and instructions. `prepare-sim` reads task IDs, native
names and step limits through `kinex_sim.catalog.tasks()`. For RoboDojo it records
the saved layouts returned by `kinex_sim.catalog.instances()` and the upstream revision.

HandsOn bundles its assets and runs full preparation in the simulator image.
For external assets the Docker build installs Kinex-Sim and runs `prepare --runtime-only`. A temporary
container runs `prepare --assets-only` offline with a read-only bind mount of the
simulator's asset directory. Docker commits the resulting links and readiness
records to the image. The mounted files stay on the host. Generated Compose files
restore the same mount at the same absolute path in `sim` alone.

`prepare` adds the Kinex-Eval wheel to the prepared simulator image and builds
the agent image with Kinex and Kinex-Eval. Kinex-Sim stays in the simulator image.
The runner discovers generated `task.toml` files under `generated/taskNN/`.

Prepared task packages record the Git revision of each source and the images they
use. Run `kinex-eval prepare-sim` after updating Kinex-Sim, and `kinex-eval prepare`
after updating Kinex, Kinex-Sim or the harness.

Each task has two Compose services: `main` runs the agent as UID 1000; `sim`
runs the owner coordinator. A [closed-book](kinex-sim.md#closed-book-families) task adds
`egress`, the agent's one way out. The shared volume separates public device exports
from root-only owner state. Only the root verifier can access the owner socket
and retained evidence. Agent files cannot determine scores.

The coordinator launches one Kinex-Sim run per episode with the episode's task,
seed, native budget and stop-on-success. Agents cannot reset the world, read owner
parameters or subscribe to spectator views. Each episode starts a fresh run and
conversation.

## Public workspaces

For each episode the coordinator calls Kinex-Sim's `setup()` with the same task,
seed, configuration and ROS domain as `launch()`. Kinex-Sim selects the robot and
exports its workspace, including any task-specific or seed-specific changes.
The coordinator removes reset operations and derives ROS permissions from the
exported profiles. Kinex receives the device profiles and robot specification in
`.kinex/devices/` and `.kinex/workspace.yaml`. The manifest controls whether
tools, skills and memos persist. Task01, task04 and task06 start each episode with a
fresh workspace and conversation. Every family's `instruction.md` is the task
goal, the manifest's `supplement` if it has one, and one paragraph of the shared
[episode template](../src/kinex_eval/task_harness/templates/episode-instruction.md):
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
