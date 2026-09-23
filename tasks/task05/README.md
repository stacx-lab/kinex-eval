# Task 05: BEHAVIOR long-horizon household activities

Five activities use **R1Pro**, physical grasping and native BDDL success rules.
Selection comes from the pinned challenge task catalog and BDDL definitions,
with [BEHAVIOR's challenge documentation](https://behavior.stanford.edu/challenge/index.html)
as the public reference. The source snapshot contains 50 tasks with complete
scene/instruction metadata; additional entries without instructions are excluded.

| Activity | Structural challenge |
|---|---|
| `assembling_gift_baskets` | Distribute 16 objects, one of each category per basket |
| `picking_up_trash` | Move three soda cans from the living room into the kitchen trash can |
| `bringing_water` | Retrieve two bottles, bring them to the coffee table and close the fridge |
| `preparing_lunch_box` | Pack the specified food and tea in one box and close the fridge |
| `outfit_a_basic_toolbox` | Pack five tools, keep the toolbox on the table and close it |

Version 0.2.0 selects explicit containment, support and fixture-state goals from
the pinned instructions and BDDL. It replaces the cooking, desk and household
sorting tasks. These tasks combine repeated grasping, navigation and articulated
fixtures; gallery durations are planning references, not measured agent success.
The selection does not claim a global difficulty ranking or leaderboard equivalence.

The manifest specifies three learning episodes with explicit **training instance
IDs 0, 1, 2**, seeds 0, 1, 2, task-specific 30,000–140,000-action-frame limits and a 28,800-second
wall-clock guard. At 30 Hz, these limits allow about 17–78 minutes of simulated action,
independent of model thinking time. They reserve roughly five times each gallery
demonstration duration; see the per-activity [budget table](../../docs/task-budgets.md).
This budget is an
RLE protocol choice for long activities, not an official BEHAVIOR horizon.
Changing a seed alone does not change the instance. The owner verifies activity,
scene, instance ID, train split, physical grasping and state/instance hashes.
Missing instances fail preparation/startup; the harness never substitutes them.

Every episode uses a fresh world and conversation. Learned resources persist only
within the same subtask; episode one is zero-shot. Native success, action-frame
exhaustion, native termination and explicit stop freeze the world. Only native
completion receives binary reward. Invalid evidence halts later episodes.

From the repository root, with explicit existing acceptance settings
`OMNI_KIT_ACCEPT_EULA=YES` and `ROBOENV_BEHAVIOR_ACCEPT_LICENSE=YES`:

```sh
rlebench list task05
make sim-behavior
make task05
```

The self-contained image installs pinned OmniGibson/Isaac dependencies and acquires
licensed robot, scene and **2026 challenge instance** bundles through RoboEnv.
Authoring does not accept terms, download assets or build this large image.
Generated Harbor packages stay in ignored `generated/task05/`. Full native state,
commands and journals remain private. State-record validation is separate from
GPU execution and fresh-process replay. The bundled
`roboenv_runtime.adapters.native_replay` command can render native cameras at a
configurable height during command replay, using separate render products.
`--video-dir`, `--height`, `--stride` and `--cameras` select storage and media settings.
Initial/final state, control targets, budget and verdict must match; original
intermediate states are not recorded for per-frame comparison. Lightweight
publication includes edited MP4s and replay/camera/media checks, while full
recordings and render sources stay on selected artifact storage. Rebuild images
for runtime changes. CPU tests prove neither native rendering nor activity solvability.
