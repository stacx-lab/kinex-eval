# Task 04: RoboDojo language-conditioned and multi-stage manipulation

Five native tasks use the **ARX X5** dual-arm rig and native saved-layout resets.
Selection follows the [RoboDojo benchmark](https://robodojo-benchmark.com/) and
pinned `task/RoboDojo/tasks/*.py` predicates. Version 0.2.0 favors visible containers, ordered stacking and articulated storage.
Native success predicates are unchanged; solvability with the current device
harness still requires native validation.

| Native task | Structural challenge |
|---|---|
| `stack_blocks_by_language` | Stack three blocks in the current goal's color order |
| `classify_objects_by_language` | Sort all objects into the three specified baskets |
| `fill_egg_holder` | Place four eggs in the holder and close its lid |
| `store_laptop_and_headphones` | Hang the headset, close the laptop and place it in its vertical stand |
| `put_bottles_into_dustbin` | Dispose of four bottles, using handovers when needed |

Every instruction includes the native arm-return completion condition: record
both starting poses from public device feedback before moving, then return both
arms after releasing the objects. Language-conditioned assignments must come
from this episode's `roboenv describe`, not a fixed color or category sequence.

The manifest sets **11,000 native action frames for classification and 10,000 for
other tasks**; see the [budget rationale](../../docs/task-budgets.md). This practice
budget overrides the native EvalEnv horizon as well as the owner limit. Native
success predicates and other terminal conditions still apply; scores do not claim
official horizon equivalence. Control intervals follow each native
`collect_interval * physics_dt`.
The three learning episodes use seeds 0, 1, 2
as indices into the native saved-layout collection. The owner records the actual
layout IDs, and both startup and verification reject reuse across episodes.
Missing layouts or unsupported support-arm configurations are infrastructure
errors, not scored manipulation failures.

Every episode gets a fresh world and conversation, a 28,800-second wall-clock
guard and one attempt. Learned resources persist only within a subtask. Only the
first episode is zero-shot. Agent instructions explicitly request the current
native goal through `roboenv describe`, because scene labels are resolved at reset.
Native completion determines binary reward; partial progress is retained as
`native_reward` and never promoted to success. The native reward program remains
owned by RoboEnv and is not re-registered by the RLE harness.

From the repository root, after explicitly accepting the Isaac Sim terms through
the existing environment setting `OMNI_KIT_ACCEPT_EULA=YES`:

```sh
rlebench list task04
make sim-robodojo
make task04
```

The image uses CUDA development libraries and RoboEnv's pinned Isaac/RoboDojo
installation. It verifies the public ARX asset closure; YAM conversion is outside
this selected embodiment and is not triggered by this image recipe. Preparation
can download large assets and is separate from task authoring. It does not run
model evaluation. Generated Harbor packages stay in ignored `generated/task04/`.
Native state/command evidence is retained privately. The bundled
`roboenv_runtime.adapters.native_replay` command renders native cameras during
fresh-process command replay with configurable `--video-dir`, `--height`,
`--stride` and `--cameras`. Separate render products preserve evaluation camera
settings. Initial/final state, control targets, budget and verdict must match;
intermediate trajectories are not compared with original per-frame records.
The lightweight edition carries edited MP4s and replay/camera/media checks.
Keep full recordings and rendering output on selected artifact storage, and
rebuild simulator images for runtime changes. Native GPU smoke and rendered
replay remain separate validation gates.
