# Task 05: BEHAVIOR long-horizon household activities

Eight activities use **R1Pro**, physical grasping and native BDDL success rules.
Selection comes from the pinned challenge task catalog and BDDL definitions,
with [BEHAVIOR's challenge documentation](https://behavior.stanford.edu/challenge/index.html)
as the public reference. The source snapshot contains 50 tasks with complete
scene/instruction metadata; additional entries without instructions are excluded.

| Catalog | Challenge index | Activity | Structural challenge |
|---|---:|---|---|
| 01 | 26 | `assembling_gift_baskets` | Distribute 16 objects, one of each category per basket |
| 02 | 04 | `can_meat` | Pack exactly two cooked bratwursts per jar, return both jars to the cabinet and close jars and cabinet |
| 03 | 16 | `moving_boxes_to_storage` | Carry two containers to the garage and stack them, in either order |
| 04 | 29 | `clean_up_your_desk` | Organize books, folders and writing tools, place the specified objects on the desk and close the laptop |
| 05 | 30 | `setting_the_fire` | Arrange newspaper and firewood in the fireplace, ignite the pile and turn the lighter off |
| 06 | 37 | `clean_a_trumpet` | Use the brush to remove dust from the cornet |
| 07 | 43 | `slicing_vegetables` | Dice all five vegetables and close the refrigerator |
| 08 | 47 | `freeze_pies` | Pack each pie in a separate container, place both in the refrigerator, close it and wait until both pies freeze |

Challenge indices are zero-based positions in the pinned task index; catalog
numbers identify RLE paths. Version 0.3.0 keeps gift-basket assembly and replaces
trash collection, water delivery, lunch-box packing and toolbox packing with the
seven additions above. All eight instructions match the native challenge text.
The set covers allocation, navigation, nested containment, articulated fixtures,
tool use and state changes. Adoption is provisional: agent failure rates and
task-solving performance remain unverified. Gallery durations guide budgets only.
The bounded `freeze_pies` initialization check did not finish within 300 seconds;
its startup still needs validation. This is not an agent failure.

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
