# Task 05: BEHAVIOR long-horizon household activities

Five activities use **R1Pro**, physical grasping and native BDDL success rules.
Selection comes from the pinned challenge task catalog and BDDL definitions,
with [BEHAVIOR's challenge documentation](https://behavior.stanford.edu/challenge/index.html)
as the public reference. The source snapshot contains 50 tasks with complete
scene/instruction metadata; additional entries without instructions are excluded.

| Activity | Structural zero-shot challenge |
|---|---|
| `assembling_gift_baskets` | Distribute 16 objects correctly among four baskets |
| `canning_food` | Retrieve, cut, keep food categories separate, store bowls and close fixtures |
| `make_pizza` | Collect ingredients, cut objects, assemble toppings and trigger cooking |
| `clean_up_your_desk` | Organize multiple object categories and manipulate a laptop |
| `sorting_household_items` | Move items between rooms and satisfy several containment/spatial relations |

These tasks combine long sequences, object-state changes and precision or
navigation. Catalog demonstration duration is supporting context only, not a
zero-shot success measurement. The selection does not claim a global hardest-five
ranking or official leaderboard equivalence.

The manifest specifies three learning episodes with explicit **training instance
IDs 0, 1, 2**, seeds 0, 1, 2, task-specific 80,000–140,000-action-frame limits and a 28,800-second
wall-clock guard. At 30 Hz, these limits allow about 44–78 minutes of simulated action,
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
