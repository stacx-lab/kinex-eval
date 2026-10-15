# RoboBridge native-control families

Task08–10 use version `0.10.4-robobridge` with provider `robobridge`, retaining
the curated goals and control budgets from `0.10.3-native-steps`.
Existing task01–06 continue using RoboEnv. The shared harness owns protocols,
workspaces, images, verification and reporting; RoboBridge owns native simulation.

| Family | Selected / catalog | Control | Native step limit |
|---|---:|---|---:|
| task08 LIBERO | 40 / 40 | OSC_POSE | 600 |
| task09 RoboTwin | 50 / 50 | Joint/gripper targets (qpos), 25 Hz | 400–1,700 |
| task10 RoboDojo | 42 / 42 | Named joint/gripper targets, native interval | 1,875 |

LIBERO accepts 600 agent actions without RoboEnv's five initialization
actions. Each RoboTwin action advances one fixed 25 Hz interval (10 physics ticks)
toward an absolute joint target, without TOPP or path planning, so the 400–1,700
limits allow 16–68 seconds of simulation, as in task03. RoboDojo uses its native
action counter and observation interval with the configured horizon. EE actions
are unsupported in RoboTwin and RoboDojo.

The curated goals, seed overrides, initial-state index 0, one-episode protocol,
28,800-second wall timeout and RoboDojo random-variant exclusions are retained.
Seeds are exact selections. A rejected RoboTwin expert prepass fails initialization;
no automatic seed substitution occurs. For an authorized paired campaign, if the
requested seed cannot initialize, the campaign must explicitly select a common
seed that initializes both Codex + RoboBridge and Kinex + RoboEnv before model
execution. Record the requested seed, failed initialization attempts, effective
common seed and both providers' receipts; apply the same seed to the pair. This
is an initialization admission rule, not permission to retry measured task failures.
Do not alter frozen results or silently change manifest defaults. No source
task01–06 definitions change.

## Preparation

Use the [stacx-lab/robobridge](https://github.com/stacx-lab/robobridge) companion.
Use a companion runtime supporting streaming recording v4 and the single
`--record` switch. Runtime and owner images must contain matching companion and
harness sources. The recording policy uses HD views for LIBERO/RoboTwin and native
frames for RoboDojo.
Clone it as `../robobridge`; `make install` stages and installs its SDK/runtime along
with the other companions. The sibling checkout is the default source
(`--robobridge ../robobridge`). Prepare its native assets first. `prepare-sim task08|task09|task10` builds independent images from
RoboBridge's source pins, managed patches, dependency locks and asset depots.
NVIDIA EULA acceptance defaults to YES per the project owner's existing acceptance.
Each image contains its runtime and assets. RoboDojo's asset depot is approximately
39 GiB; allow at least 100 GiB of free Docker storage for the build context,
image layers, Isaac dependencies and temporary build files. `prepare` builds the small owner and
agent layers, then generates Harbor tasks. `--ids` selects a subset as usual.

Simulator receipts live under `.local/simulators/robobridge-BACKEND/`; task outputs
under `generated/taskNN/`. Provider-specific labels and caches prevent reuse or
cleanup of RoboEnv simulator images. The runtime marker is `rlebench/task-harness/7`;
rebuild prepared owner/agent images before generating tasks with this harness.

## Agent and owner boundary

A fresh worker serves each episode on the simulator container's port 8123.
An optional manifest `environment.port` overrides it and propagates to the connection file.
The agent's `ROBOBRIDGE_CONNECTION_FILE` points to an atomically replaced public
endpoint/token file. SDK helpers and CLI operations read it on each new client.
Explicit endpoints and tokens remain supported; `--port` addresses localhost.
Owner tokens and the local owner registry are never shared with the agent.

`harness.md` documents action shapes, ordering, units, controller semantics,
observation fields, camera intrinsics/extrinsics and robot coordinate conventions.
Unavailable calibration is identified. Curated instruction placeholders are bound inside
RoboBridge by name (manifest bindings map each placeholder to itself); only the
resolved instruction is public, and the harness verifies it against the catalog
goal. Observations keep camera and proprioception fields with native values and
types; object poses, state aggregates and segmentation IDs are omitted. `act()`
returns None; `obs()` reads the cached control-step snapshot. Public `status()`
omits rewards and success.
Kinex uses the same SDK/CLI and references, without device profiles.

The root verifier finalizes the worker, validates MessagePack evidence and the
length-prefixed journal, then grades native success. It checks configuration,
episode identity, source provenance, budget accounting and completed operations.
Unstable RoboDojo episodes and failed actions are invalid. Agent-authored files
cannot establish success. Artifacts omit credential files.

When `environment.recording` is enabled, task08–10 pass the single `--record`
switch and retain native camera frames after reset and every control step.
LIBERO also records two independent 720×720 spectator views (overview and wrist);
RoboTwin records three 960×720 spectator views (overview and both wrists), using
the published configuration's camera aspect ratios. These remain owner-only.
RoboDojo reuses its three 640×480 sensor views without extra cameras or render
passes. Agent camera resolution, orientation, values and calibration remain native.

Recording views are labeled `agent` or `spectator`; `spectator_requested` is true
for LIBERO/RoboTwin and false for RoboDojo. Historical v2/v3 recordings remain
readable, including native-only and spectator channels.

Recording v4 lives in `recording/EPISODE_ID/`. Immutable RGB snapshots stream
through a bounded queue to persistent FFmpeg encoders. Finalization seals
`capture.json` and the sample-index hash into the owner verdict without waiting for
media completion. Worker teardown drains the encoder with a 30-second deadline;
the harness allows 60 seconds for worker shutdown and cleans up its process group.
`manifest.json` describes derived MP4s, received/encoded sample counts and video
checksums. Requested recording must initialize before the task becomes ready;
capture and encoding failures after startup do not change the native result.

Archives include final per-view MP4s, immutable capture metadata, the derived
manifest and the sample index within v4 recording directories. Named
`view-NN.partial.mp4` streams and `encoder.log` are retained for failure diagnosis.
`partial_videos` lists retained fragments separately from complete videos; retained
bytes do not establish decodability or full sample coverage. Raw buffers,
per-frame PNGs and unrelated temporary files are excluded. Other native evidence and agent
screenshots retain their existing export policy. Acceptance checks camera channel
provenance, capture/index/video hashes, synchronized reset/control samples, encoder
counters and decoded video counts, dimensions and rate against the sealed terminal
snapshot. Legacy v2/v3 readers retain their source-frame requirements. Each Harbor
step uses the task's 1,800-second verifier budget for finalization and evidence
export. Evidence is archived before video validation; validation uses the remaining
export time and reports media completeness separately from archive completeness.

Human presentation uses spectator views for LIBERO/RoboTwin and native camera videos
for RoboDojo. It can speed playback by increasing FPS while keeping every source
frame. Historical HD recordings can still present their retained spectator views.
LIBERO sensor playback is vertically flipped
when native images use OpenGL coordinates. MP4s use lossy H.264 encoding; raw
source pixels are not retained by v4.
Coverage means reset and every control step, not every physics tick. Video duration
includes the initial frame interval; simulation duration comes from owner evidence.
Unlike RoboEnv's default 10 simulation FPS scheduler, this minimal implementation
uses RoboBridge's native control cadence; it adds no resampling or terminal holds.

Queue submission waits at most two seconds under backpressure; a stall marks
recording incomplete rather than silently dropping samples. CPU contract and
media checks validate lifecycle and artifact integrity. Native rendering overhead,
GPU throughput and long-run reliability require separate checks on the prepared
backend. Source changes take effect only in images built from those sources.

These families use version `0.10.4-robobridge`. Publishing results or running paid
agent campaigns requires a separate request.
