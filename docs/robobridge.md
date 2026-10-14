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

LIBERO receives main's 600 agent actions without RoboEnv's five initialization
actions. Each RoboTwin action advances one fixed 25 Hz interval (10 physics ticks)
toward an absolute joint target, without TOPP or path planning, so the 400–1,700
limits allow 16–68 seconds of simulation, as in task03. RoboDojo uses its native
action counter and observation interval with main's explicit override. EE actions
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
It must include the [HD recording implementation](https://github.com/stacx-lab/robobridge/pull/3):
recording v3, unified HD `--record` and `--defer-recording-encode`;
earlier native-frame-only runtime builds do not satisfy this harness contract.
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
cleanup of RoboEnv simulator images. The runtime marker is `rlebench/task-harness/6`;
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

When `environment.recording` is enabled, the owner retains native sensor PNGs and
requests independent 720-high spectator views for all three backends, including
RoboDojo. This is the standard recording configuration for task08–10; no separate
HD/non-HD benchmark variant is needed. The two channels have different uses:

| Channel | Images | Consumer |
|---|---|---|
| `agent` | Native camera resolution, orientation, values, types and calibration | `obs()` / SDK / CLI and retained sensor evidence |
| `spectator` | Independently rendered overview and wrist views, height 720 with matching aspect ratio, top-left RGB | Owner recording and human presentation only |

Spectator rendering reads the live scene after reset and every native control step.
It adds no physics actions and does not resize or replace agent sensors. LIBERO
uses a separate GL context/framebuffer, RoboTwin separate cameras tracking the live
wrist mounts, and RoboDojo separate USD cameras/render products in its shared native
render graph. No RoboEnv dependency or device abstraction is added to RoboBridge.

Separate camera outputs do not guarantee pixel isolation. A RoboDojo GPU control
with identical held targets found that online spectator rendering changes later
native RGB pixels beyond the variation between fresh runs without recording.
Agent camera resolution and calibration still match the native API. Default HD
view roles, resolution and renderer construction follow RoboEnv's spectator
approach; sampling and agent image-read timing differ, so this does not establish
identical effects on agent RGB. Historical HD/native-only controls retain their
original recording metadata and results.

Recording v3 lives in `recording/EPISODE_ID/`. Finalization seals `capture.json`
and the sample-index hash into the owner verdict before encoding. The harness saves
the native result and shuts down the simulator, then runs FFmpeg offline with a
600-second encoding deadline and a 610-second process-group deadline. Encoding
failures leave the source PNGs and native result intact. `manifest.json` describes
derived MP4s; archives also retain the immutable capture and sample index. Acceptance
checks channel provenance, capture and PNG hashes, synchronized reset/control samples and
decoded video counts, dimensions and rate against the sealed terminal snapshot.
Legacy v2 recordings remain supported.

Human presentation prefers spectator views, orders the overview before wrist views,
and can speed playback by increasing FPS while keeping every source frame. Agent
sensor views remain in the evidence. LIBERO sensor playback is vertically flipped
when native images use OpenGL coordinates; raw PNGs retain their original convention.
Coverage means reset and every control step, not every physics tick. Video duration
includes the initial frame interval; simulation duration comes from owner evidence.
Unlike RoboEnv's default 10 simulation FPS scheduler, this minimal implementation
uses RoboBridge's native control cadence; it adds no resampling or terminal holds.

Extra rendering and PNG writes remain synchronous on the simulator thread. CPU
contract and offline media checks establish API separation and bounded encoding,
not GPU pixel parity, rendering latency or long-run reliability. Those require a
native recording check on each prepared backend. Rebuild affected simulator and
owner images before using these source changes in a new campaign.

These families use version `0.10.4-robobridge`. Publishing results or running paid
agent campaigns requires a separate request.
