# Execution and evidence

Harbor schedules agents, enforces deadlines and collects logs. RoboEnv and
RoboBridge own simulation, their public control interfaces and native task
verification. RLE-Bench defines the evaluation protocol, prepares agent
workspaces and reports results.

## Images and lifecycle

`prepare-sim` builds a self-contained simulator and exports its catalog.
`prepare` reuses it, builds the task owner and agent images, then generates Harbor
tasks under `generated/taskNN/`. Content hashes identify build inputs. The runner
discovers generated `task.toml` files directly.

Prepared task packages record their source and image identities. Run
`rlebench prepare` again after updating companion sources or the installed
runtime so the task and agent images use the selected versions. Existing
packages retain the sources and images recorded at preparation.

Each task has two Compose services: `main` runs the agent as UID 1000; `sim`
runs the owner coordinator. The shared volume separates public device exports
from root-only owner state. Only the root verifier can access the owner socket
and retained evidence. Agent files cannot determine scores.

RoboEnv `launch` receives the task YAML, catalog, native interpreter and runtime
paths. The owner controls seeds, initialization, `max_steps` and
`stop_on_success`. `status` exposes lifecycle and budget; `stop` finalizes the
world and returns its native judgment. The worker is released while the
supervisor retains idempotent stop/status responses until close. Clients cannot
reset or restore the world. Each episode starts a fresh service and conversation.

## Public workspaces

RoboEnv's `export_documentation` provides live device facts, schemas and
connections. Common setup supplies `instruction.md`, a self-contained
`harness.md`, and `tools/`, `skills/` and `memos/` directories.

The Kinex adapter projects the same public facts into `.kinex/workspace.yaml`,
`.kinex/devices/`, `.kinex/tools/`, `.kinex/skills/` and `.kinex/memos/`. Its hook
runs before each episode, after Harbor uploads step files. Connections refresh;
learned resources persist. Common setup does not select an agent. Owner
observations, hidden seeds and verifier code never enter either workspace.

## Evidence and storage

The verifier checks private terminal records, initialization identity and the
owner action journal. Reports keep native success, evidence validity and agent
execution status separate. Provider errors do not establish a physical cause.

RoboEnv families record spectator views at the default 10 simulation FPS.
RLE archives original MP4s, `manifest.json`, `frames.jsonl` and diagnostics under
`episode/evidence/recording/` in `verifier/evidence.tar.gz`. Finalized video is
not proof of lossless capture; native frame/drop counters remain authoritative.
Native results are saved before export. Export has a separate five-minute limit,
retains partial archives and records failures in `verifier/artifacts.json`.
Worker caches, application data and temporary files are excluded from evidence
archives. Agent sessions and usage are retained separately. The verifier saves
tools, skills and memos in each episode's `workspace.tar.gz`, with per-file hashes
in `workspace.json`.

Companion sources and assets persist in `third_party/`; simulator outputs live
in `.local/simulators/`, task builds in `.local/prepared/`, and evidence in `jobs/`.
Ownership records restrict cleanup to generated outputs and labeled images.

## Native interfaces

Task08–10 select RoboBridge through the shared provider boundary. They follow the
same preparation, coordinator, root verifier, workspace and reporting lifecycle.
Native observation/action documentation replaces device exports; owner evidence
uses RoboBridge’s sealed MessagePack journal. Simulator receipts, images and caches
are provider-specific. See [native integration](robobridge.md).

RoboBridge records native sensor cameras after reset and each control step, with
independent 720-high spectator views for LIBERO and RoboTwin. Only the native
images reach the agent. Recording v4 archives retain per-view MP4s, `capture.json`,
`manifest.json` and `samples.jsonl` under `recording/EPISODE_ID/`. Raw RGB frames
stream through a bounded encoder queue without per-frame PNGs. Owner finalization
seals capture metadata; worker teardown drains and closes the encoder before the
harness exports evidence. Named `.partial.mp4` streams and `encoder.log` are retained
for failure diagnosis; raw buffers and unrelated temporary files are excluded.
Partial media is reported separately and never satisfies recording completeness.
Agent screenshots and native evidence outside recording remain intact.

Recording acceptance binds immutable capture metadata, the sample index, encoder
counters, video checksums and decoded counts/rates to the owner terminal snapshot.
Legacy v2/v3 recordings still require their original source frames and bindings.
CPU checks do not certify native render isolation or physical replay.
