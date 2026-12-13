# Task 01: RoboCasa official evaluation tasks

The [catalog](catalog/) contains the exact 50 `TARGET_TASKS`, in official group
and task order, from [RoboCasa `456174f6`](https://github.com/robocasa/robocasa/blob/456174f62b89b8fca99eaaf33949c29fec9cfc2a/robocasa/utils/dataset_registry.py).
The [manifest](manifest.yaml) pins version `0.16.0-kinex-sim`: two independent
seeds, **20 and 21**, per task on the target scene split, **100 episodes** in total,
using the PandaOmron robot. These are the episodes of the
[Kinex Benchmark](https://huggingface.co/spaces/stacx-lab/kinex-benchmark)'s RoboCasa results.

| Group | Catalog positions | Tasks | Episodes |
|---|---|---:|---:|
| Atomic-Seen | 01–18 | 18 | 36 |
| Composite-Seen | 19–34 | 16 | 32 |
| Composite-Unseen | 35–50 | 16 | 32 |

## Episode protocol

Each task/seed pair becomes a separate single-episode Harbor task, with its own
agent container, conversation, workspace, native environment and evidence.
There is no cross-episode memory or previous-result feedback. Runs use one
attempt, no automatic retries and no trajectory resume. Seeds are private
owner inputs; they are not included in agent instructions.

The simulator's initialized `get_ep_meta()["lang"]` is the task goal given to
the agent before its first model call. Catalog instructions are previews only;
missing or unresolved native language fails initialization instead of falling
back to a rewritten goal.

The prompt follows the RoboDojo native-instruction form ([task04](../task04/README.md)), adapted to the
mobile manipulator: the native goal, then the
[RoboCasa prompt template](../../src/kinex_eval/task_harness/templates/robocasa-native-instruction.md).
It keeps task04's stepped timing, budget, access and completion guidance, with
brief mobile-manipulation checks; Kinex's device profiles describe the robot.
As in task04, `harness.md` is empty.

## Robot configuration

The manifest selects no configuration, so episodes run Kinex-Sim's default RoboCasa rig, `basic`: the arm
takes absolute `arm/joint_target` points for `robot0_joint1..7`, which robosuite's `JOINT_POSITION` controller
tracks, the torso lift takes `torso/joint_target`, and the gripper takes `gripper/target` grip values, all on
topics. The base is normalized `base/velocity` with odometry, and the three cameras (`camera_left`,
`camera_right`, `camera_wrist`) are 256×256 RGB-D. The workspace ships no library. Other configurations run the
same episodes as separate cohorts: `--sim-config v10` adds a tool and skill library, and `--sim-config goals`
takes `move`, `grasp` and `release` goals on upstream's `OSC_POSE` controller with `kinex.lib.perception`.
Protocols 0.14.0 and 0.15.0 ran other rigs on the pretrain split at seeds 0–4; their results are not one
cohort with this protocol's.

Each task uses its official registry horizon, Kinex-Sim's catalog step limit, **450–4,350 control steps at
20 Hz**, with stepped execution, native stop-on-success, spectator recording
and an **eight-hour agent wall limit per episode**. Idle reasoning does not
advance physics. The v1.0.1 horizon increase is already included in the pinned
values; no further multiplier is applied.

## Scenes and official comparability

The manifest fixes `environment.scene.split: target`, the scene pool of the
official foundation-model learning evaluation: kitchens and object instances held
out from pretraining. A task set and a scene split are independent choices: both
scene pools can run these same 50 tasks.

| Scene split | Kitchens | Objects | Official setting |
|---|---|---|---|
| `target` | 10 pairs `(i, i)`, i = 1–10, subject to native task exclusions | Instances held out from pretraining | [Foundation model learning](https://robocasa.ai/docs/build/html/benchmarking/foundation_model_learning.html) |
| `pretrain` | Layouts 11–60 × styles 11–60, subject to native task exclusions | Pretraining instances | [Multi-task learning](https://robocasa.ai/docs/build/html/benchmarking/multitask_learning.html) |

No layout or style is pinned manually. Native sampling chooses an allowed
kitchen for the requested split and seed. The verifier checks the recorded
split, layout/style range, 20 Hz clock, task, seed, budget and native verdict.
"Seen" and "unseen" refer to task membership in the official pretraining task
set; they make no claim about the Kinex model's training data. Target scenes
are held out from pretraining, but official foundation-model experiments may
fine-tune on target demonstrations.

Different seeds may select the same kitchen; objects and placements also vary.
Two seeds do not guarantee two distinct kitchens.

Alignment covers task membership, per-task horizons, native task language,
PandaOmron, scene sampling within the selected pool and native binary success.
This is a **Kinex + Kinex-Sim evaluation**, not a reproduction of the official
learned-policy benchmark:

- [Official evaluation](https://robocasa.ai/docs/build/html/benchmarking/benchmarking_overview.html)
  uses 50 scenarios per task; this protocol uses two. Fresh seed-20 and seed-21 environments
  do not reproduce the official scripts' RNG sequence. The Openpi reference,
  for example, defaults to seed 7 and repeatedly resets one environment.
- Kinex-Sim's basic rig commands absolute joint positions through robosuite's
  `JOINT_POSITION` controller, in place of upstream's `OSC_POSE` arm and delta
  torso. Official policies send the composite controller's per-step deltas.
- Kinex-Sim exposes the three 256×256 cameras that upstream's evaluation
  observes, with registered depth that official policies do not observe, and
  calibration and robot descriptions. Official policy preprocessing differs.
  Spectator video is evaluator evidence, not an agent camera.
- Kinex uses code/tools and model reasoning with an eight-hour wall limit.
  This does not match a learned policy's inference or training budget.

Report the three task groups separately (36/32/32 planned episodes). An overall
100-episode mean weights tasks equally when both seeds are complete; an
unweighted mean of the three groups is a different statistic. Missing or invalid
episodes must remain visible. `kinex-eval summarize` distinguishes independent
results from learning curves, retains task IDs and seeds, and refuses to score
duplicate task/seed pairs. Its valid-episode rate is descriptive until the
planned cohort is complete.

## Prepare and inspect

```sh
kinex-sim prepare robocasa
make sim-robocasa
make task01
kinex-eval list task01
kinex-eval run task01 -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

Generation produces directories such as `01-close-blender-lid-seed-20` through
`50-weigh-ingredients-seed-21`. Rebuild affected images and regenerate task01
after updating the harness.
Before a paid run, freeze the model, endpoint, reasoning effort, service tier,
request limits, effective source and image identities, and worker allocation.
Perform a native smoke test and inspect initialized language, scene evidence,
termination and recordings. CPU contract tests do not establish native success.
See [models](../../docs/models.md) and [runtime preparation](../../docs/kinex-sim.md).

## Library configurations

`kinex-eval run task01 ... --sim-config v10` runs the same episodes on Kinex-Sim's `v10`: the `basic` rig (joint
targets for the arm and torso, grip targets for the gripper, RGB-D cameras) with library version V10 in the
workspace. It uses the prepared images. See [Kinex-Sim options](../../docs/kinex-sim.md#kinex-sim-options).

## Task list and native horizons

| Position | Group | Native task | Control steps |
|---:|---|---|---:|
| 01 | atomic_seen | `CloseBlenderLid` | 900 |
| 02 | atomic_seen | `CloseFridge` | 900 |
| 03 | atomic_seen | `CloseToasterOvenDoor` | 450 |
| 04 | atomic_seen | `CoffeeSetupMug` | 600 |
| 05 | atomic_seen | `NavigateKitchen` | 450 |
| 06 | atomic_seen | `OpenCabinet` | 1050 |
| 07 | atomic_seen | `OpenDrawer` | 750 |
| 08 | atomic_seen | `OpenStandMixerHead` | 450 |
| 09 | atomic_seen | `PickPlaceCounterToCabinet` | 750 |
| 10 | atomic_seen | `PickPlaceCounterToStove` | 600 |
| 11 | atomic_seen | `PickPlaceDrawerToCounter` | 750 |
| 12 | atomic_seen | `PickPlaceSinkToCounter` | 900 |
| 13 | atomic_seen | `PickPlaceToasterToCounter` | 600 |
| 14 | atomic_seen | `SlideDishwasherRack` | 450 |
| 15 | atomic_seen | `TurnOffStove` | 750 |
| 16 | atomic_seen | `TurnOnElectricKettle` | 450 |
| 17 | atomic_seen | `TurnOnMicrowave` | 450 |
| 18 | atomic_seen | `TurnOnSinkFaucet` | 600 |
| 19 | composite_seen | `DeliverStraw` | 2550 |
| 20 | composite_seen | `GetToastedBread` | 3000 |
| 21 | composite_seen | `KettleBoiling` | 1500 |
| 22 | composite_seen | `LoadDishwasher` | 1800 |
| 23 | composite_seen | `PackIdenticalLunches` | 3900 |
| 24 | composite_seen | `PreSoakPan` | 2400 |
| 25 | composite_seen | `PrepareCoffee` | 1800 |
| 26 | composite_seen | `RinseSinkBasin` | 1350 |
| 27 | composite_seen | `ScrubCuttingBoard` | 1200 |
| 28 | composite_seen | `SearingMeat` | 4350 |
| 29 | composite_seen | `SetUpCuttingStation` | 2400 |
| 30 | composite_seen | `StackBowlsCabinet` | 2100 |
| 31 | composite_seen | `SteamInMicrowave` | 2100 |
| 32 | composite_seen | `StirVegetables` | 2400 |
| 33 | composite_seen | `StoreLeftoversInBowl` | 2550 |
| 34 | composite_seen | `WashLettuce` | 1650 |
| 35 | composite_unseen | `ArrangeBreadBasket` | 4350 |
| 36 | composite_unseen | `ArrangeTea` | 2250 |
| 37 | composite_unseen | `BreadSelection` | 1950 |
| 38 | composite_unseen | `CategorizeCondiments` | 1650 |
| 39 | composite_unseen | `CuttingToolSelection` | 1200 |
| 40 | composite_unseen | `GarnishPancake` | 2700 |
| 41 | composite_unseen | `GatherTableware` | 2250 |
| 42 | composite_unseen | `HeatKebabSandwich` | 2700 |
| 43 | composite_unseen | `MakeIceLemonade` | 3000 |
| 44 | composite_unseen | `PanTransfer` | 1800 |
| 45 | composite_unseen | `PortionHotDogs` | 2250 |
| 46 | composite_unseen | `RecycleBottlesByType` | 2850 |
| 47 | composite_unseen | `SeparateFreezerRack` | 2400 |
| 48 | composite_unseen | `WaffleReheat` | 4050 |
| 49 | composite_unseen | `WashFruitColander` | 3150 |
| 50 | composite_unseen | `WeighIngredients` | 3000 |
