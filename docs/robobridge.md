# RoboBridge native-control families

Task08–10 use [RoboBridge](https://github.com/stacx-lab/robobridge) for simulation
and native control. RLE-Bench provides task protocols, agent workspaces, Harbor
execution, verification and reporting. These families use protocol version
`0.10.4-robobridge`; task01–06 use RoboEnv with `0.10.3-native-steps`.

| Family | Tasks | Action interface | Control budget |
|---|---:|---|---:|
| [task08 LIBERO](../tasks/task08/README.md) | 40 | OSC_POSE, 20 Hz | 600 |
| [task09 RoboTwin](../tasks/task09/README.md) | 50 | Absolute joint/gripper targets, 25 Hz | 400–1,700 |
| [task10 RoboDojo](../tasks/task10/README.md) | 42 | Named joint/gripper targets, native interval | 1,875 |

The families share task02–04's curated goals, ordering and one-episode protocol
with an eight-hour agent wall limit. LIBERO uses initial-state index 0 and accepts
600 agent actions without RoboEnv's five initialization actions. RoboTwin advances
10 physics ticks per action without trajectory planning, allowing 16–68 seconds
of simulation. RoboDojo uses its native action counter and observation interval.
RoboTwin and RoboDojo do not accept EE actions.

[Fixed seeds](task-seeds.md) are recorded in each manifest and catalog. Three
RoboTwin tasks have different seeds by provider; those pairs are not same-seed
trials. Initialization failures are reported at the configured seed without
substitution. See [control budgets](task-budgets.md) for protocol sources.

## Preparation

Place the companion checkout at `../robobridge` and follow its
[setup guide](https://github.com/stacx-lab/robobridge/blob/main/docs/setup.md) to
prepare the selected backend and assets. `make install` stages and installs the
SDK/runtime. Populated `third_party/robobridge` sources are reused.

```sh
make sim-native-libero
make task08
rlebench run task08 -a codex -m openai/MODEL --device cuda:0 --dry-run
```

For RoboTwin use `make sim-native-robotwin` and `make task09`; for RoboDojo use
`make sim-native-robodojo` and `make task10`. Direct `rlebench prepare-sim` and
`rlebench prepare` commands accept `--robobridge PATH`; `prepare --ids ID ...`
selects a subset.

Simulator images contain pinned sources, managed patches, isolated dependencies
and assets. RoboDojo requires Isaac Sim license acceptance; the runtime defaults
`OMNI_KIT_ACCEPT_EULA` to `YES`. Its asset depot is approximately 39 GiB; allow at
least 100 GiB of free Docker storage for build inputs, dependencies and layers.

Use a companion runtime supporting streaming recording v4. Rebuild simulator and
task images when their runtime inputs change. Preparation records the sources and
images used; existing generated tasks retain their prepared versions. Simulator
receipts live under `.local/simulators/robobridge-BACKEND/`, and Harbor tasks under
`generated/taskNN/`. Provider-specific caches keep RoboEnv and RoboBridge images
separate.

## Agent interface

A fresh worker serves each episode on port 8123 inside the simulator container;
`environment.port` can override it. `ROBOBRIDGE_CONNECTION_FILE` supplies the
agent endpoint and token. SDK helpers and CLI operations read it on each new
connection. Owner credentials and the simulator filesystem remain private.

`harness.md` documents action shapes, units, controller semantics, observations
and calibration. Curated placeholders resolve from the initialized scene before
agent startup. Observations expose camera and proprioception fields with native
values and types; privileged object state and segmentation IDs are omitted.
`act()` returns `None`; `obs()` reads the cached control-step snapshot. Public
`status()` omits rewards and success. Kinex uses this SDK/CLI interface without
device profiles.

## Evidence and recordings

The verifier finalizes the worker and checks sealed MessagePack evidence and its
journal against the task configuration, source identities and control budget.
Runtime failures and unstable RoboDojo episodes invalidate evidence. A valid
native failure still scores zero. Agent-authored files cannot establish success.

With `environment.recording` enabled, all three backends record native camera
frames after reset and every control step, plus independent owner-only 720-high
spectator views. The default configurations have two spectator views for LIBERO
and three each for RoboTwin and RoboDojo. Their widths follow the source camera
aspect ratios. Spectator views never replace the agent's native observations;
RoboDojo's spectator rendering shares the native render graph.

Recording v4 stores per-view H.264 MP4s, `capture.json`, `samples.jsonl` and
`manifest.json` under `recording/EPISODE_ID/` in the evidence archive. Capture
metadata and the sample-index hash are sealed with the owner verdict. Worker
shutdown finalizes encoding before export; the manifest reports media status,
frame counts and checksums separately from the native result.

Requested recording must initialize before the task becomes ready. Subsequent
capture or encoder failures mark media incomplete without changing the native
verdict. `.partial.mp4` files and `encoder.log` remain diagnostic artifacts;
partial videos never satisfy completeness checks. Raw RGB frames are not retained.
Legacy v2/v3 evidence still requires its original source frames and bindings.

Video validation checks provenance, hashes, synchronized reset/control samples,
encoder counts, dimensions, rate and decoded frame counts against owner evidence.
Videos include the reset and terminal frames at the native control frequency;
coverage is per control step, not per physics tick. OpenGL sensor images are
flipped only for playback. The initial frame adds one playback interval, so
simulation duration comes from owner evidence.

Each step has a 1,800-second verifier budget. Evidence is archived before video
validation, which uses the remaining export time. Archive completeness, recording
completeness and native outcomes are reported separately. See
[execution and evidence](architecture.md) for shared artifact handling and
[RoboBridge validation](https://github.com/stacx-lab/robobridge/blob/main/docs/validation.md)
for native checks.
