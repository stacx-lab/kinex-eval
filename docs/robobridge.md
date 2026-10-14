# RoboBridge native-control families

Task08–10 follow main’s `0.10.3-native-steps` protocol with provider `robobridge`.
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
no automatic seed substitution occurs. No source task01–06 definitions change.

## Preparation

Use the [stacx-lab/robobridge](https://github.com/stacx-lab/robobridge) companion.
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

Recording saves the camera frames captured after reset and every action as lossless
PNGs (`recording/EPISODE_ID/`, schema `robobridge/recording/2`) and encodes one
video per camera at the control rate when the episode ends. Exported evidence keeps
the manifest, sample index and videos; per-step PNGs remain in the owner volume.
Recording/export errors are reported separately from native scores. No extra
physics actions or rendering calls are introduced for recording.

These families use version `0.10.4-robobridge`. Publishing results or running paid
agent campaigns requires a separate request.
