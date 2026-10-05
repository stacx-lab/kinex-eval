# Task 04: RoboDojo language-conditioned and multi-stage manipulation

Ten native tasks use the **ARX X5** dual-arm rig and native saved-layout resets.
The selection follows the
[BenchMend RoboDojo gallery](https://benchmend-gallery.static.hf.space/gallery/robodojo/index.html)
and pinned `task/RoboDojo/tasks/*.py` predicates. Each selected task has one failed
original episode and no published revision. Those 0/1 results do not establish
stable difficulty under RLE's longer budget or clarified instructions. Native
success predicates are unchanged; one successful run does not establish
solvability across the selected layouts.

| Subtask | BenchMend task | Native task | Structural challenge |
|---|---|---|---|
| 01 | 07 | `make_toast` | Insert two upright bread slices, one per slot, then press the lever |
| 02 | 38 | `classify_objects_by_language` | Sort all objects into the specified baskets |
| 03 | 10 | `store_laptop_and_headphones` | Hang the headphones, close the laptop and insert it upright |
| 04 | — | `cover_blocks` | Cover blocks left to right, remember colors, then uncover red, green and blue |
| 05 | 22 | `play_Xylophone` | Use the mallet to strike every key from left to right |
| 06 | 40 | `store_tools_in_toolbox` | Fit each tool into its matching recess |
| 07 | — | `insert_tubes` | Reorient three tubes upright and insert them deeply into the rack |
| 08 | — | `deposit_coin` | Grasp a thin coin and insert it fully through the bank slot |
| 09 | — | `fasten_screws` | Seat three nuts precisely onto their matching upright bolts |
| 10 | — | `play_stacking_toy` | Assemble ten pieces into four precisely centered stacks |

Xylophone playing retains its original instruction and has no arm-return
requirement. The other nine instructions use concise clarifications
and state the native arm-return condition. Language-conditioned assignments come
from this episode's `roboenv describe`, not a fixed color or category sequence.
Cover-block instructions also state the native inverted-cup, stationary-block
and final arm-return conditions. Contact-manipulation tasks replace
`pour_by_language` and the easier `push_T` reference. Their instructions state the
complete coin insertion, nut-seating, tube-seating, and stacking-group conditions.
Coin insertion requires containment inside the bank, not bottom contact or rest.
`fasten_screws` measures nut-on-bolt assembly, not tightening torque or thread turns.
The manifest's `instruction_overrides` makes all eight static clarified instructions
the public `roboenv describe` goals as well as the agent prompts; native scoring
is unchanged. The classification task retains its reset-resolved category
assignments, combined with the catalog's completion requirements.

Nut assembly remains selected with its recorded camera-observation
limitation unresolved. Text revisions do not fix this issue, and existing
results retain the instructions actually used in those runs.

The manifest sets **20,000 native action frames per episode for every subtask**; see the
[budget rationale](../../docs/task-budgets.md). This practice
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
