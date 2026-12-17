# Task 01: RoboCasa365 leaderboard evaluation

The [catalog](catalog/) contains the exact 50 `TARGET_TASKS`, in official group
and task order, from [RoboCasa `8471065f`](https://github.com/robocasa/robocasa/blob/8471065f52d088a0070d310c0d6ed599d099089e/robocasa/utils/dataset_registry.py).
The [manifest](manifest.yaml) pins version `0.18.0-kinex-sim`. It uses the protocol of the
[RoboCasa365 leaderboard](https://robocasa.ai/leaderboard.html), upstream's
[multi-task learning](https://robocasa.ai/docs/build/html/benchmarking/multitask_learning.html) evaluation:
50 independent seeds, **1000–1049**, per task in the pretraining kitchens, **2,500 episodes** in total,
using the PandaOmron robot.

| Group | Catalog positions | Tasks | Episodes |
|---|---|---:|---:|
| Atomic-Seen | 01–18 | 18 | 900 |
| Composite-Seen | 19–34 | 16 | 800 |
| Composite-Unseen | 35–50 | 16 | 800 |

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

The prompt is the native goal, then the paragraph of the shared
[episode template](../../src/kinex_eval/task_harness/templates/episode-instruction.md) that every family uses: `world.now()` reports
the time used and allowed, keep trying until the episode ends, and what the final response does. Kinex's device
profiles describe the robot, and `harness.md` is empty.

Upstream's evaluation steps every episode until success or its horizon. An agent may end its session earlier.
The robot then keeps its last commands and goals, and the owner advances the world to the step limit or the
first success (`environment.hold_to_step_limit`). The prompt says so. An episode that Kinex-Sim stops before its
end is invalid.

## Robot configuration

The manifest selects no configuration, so episodes run Kinex-Sim's default RoboCasa rig, `basic`: the arm
takes absolute `arm/joint_target` points for `robot0_joint1..7`, which robosuite's `JOINT_POSITION` controller
tracks, the torso lift takes `torso/joint_target`, and the gripper takes `gripper/target` grip values, all on
topics. The base is normalized `base/velocity` with odometry, and the three cameras (`camera_left`,
`camera_right`, `camera_wrist`) are 256×256 RGB-D. The workspace ships no library. Other configurations run the
same episodes as separate cohorts: `--sim-config v10` adds a tool and skill library, and `--sim-config handcrafted`
takes `move`, `grasp` and `release` goals on upstream's `OSC_POSE` controller with `kinex.lib.perception`.
Earlier protocols are not one cohort with this one. Protocols 0.14.0 and 0.15.0 ran other rigs on the pretrain
split at seeds 0–4. Protocol 0.16.0 ran `basic` on the target split at seeds 20–21, the Kinex Benchmark's
RoboCasa results. Protocol 0.17.0 ran these episodes with a longer RoboCasa prompt of timing, inspection and
completion guidance.

Each task uses its official registry horizon, Kinex-Sim's catalog step limit, **450–4,350 control steps at
20 Hz**, with stepped execution, native stop-on-success, spectator recording
and an **eight-hour agent wall limit per episode**. Idle reasoning does not
advance physics. The v1.0.1 horizon increase is already included in the pinned
values; no further multiplier is applied.

The leaderboard scores with RoboCasa `8471065f`, 1.0.1 with PrepareCoffee's corrected success check
([6c8ab79f](https://github.com/robocasa/robocasa/commit/6c8ab79f)). Each episode records the RoboCasa revision its
prepared simulator runs.

## Scenes and official comparability

The manifest fixes `environment.scene.split: pretrain`. That is the scene pool of the multi-task learning
evaluation, which the leaderboard ranks. Upstream's reference script and documented commands evaluate the 50
target tasks with `split="pretrain"`. "Target" names the task set there, not the scene split.

| Scene split | Kitchens | Objects | Official setting |
|---|---|---|---|
| `pretrain` | Layouts 11–60 × styles 11–60, subject to native task exclusions | Pretraining instances | [Multi-task learning](https://robocasa.ai/docs/build/html/benchmarking/multitask_learning.html), the leaderboard |
| `target` | 10 pairs `(i, i)`, i = 1–10, subject to native task exclusions | Instances held out from pretraining | [Foundation model learning](https://robocasa.ai/docs/build/html/benchmarking/foundation_model_learning.html) |

No layout or style is pinned manually. Native sampling chooses an allowed
kitchen for the requested split and seed. The verifier checks the recorded
split, layout/style range, 20 Hz clock, task, seed, budget and native verdict.
"Seen" and "unseen" refer to task membership in the official pretraining task
set; they make no claim about the Kinex model's training data.
Different seeds may select the same kitchen; objects and placements also vary.

Alignment covers task membership, per-task horizons, native task language, PandaOmron, the pretraining scene
pool, 50 episodes per task, runs to the horizon and native binary success. The leaderboard's agentic track
accepts agents without a base policy whose inputs are policy observations. A submission discloses where this
protocol differs:

- Control: `basic` commands absolute joint positions through robosuite's `JOINT_POSITION` controller, in place
  of upstream's composite controller (`OSC_POSE` arm, delta torso), whose per-step deltas official policies send.
- Observation: Kinex-Sim exposes the three 256×256 cameras that upstream's evaluation observes, with registered
  depth that official policies do not observe, and calibration and robot descriptions. Spectator video is
  evaluator evidence, not an agent camera.
- Episodes: each seed builds a fresh environment. Upstream's reference script resets one environment 50 times
  from seed 7, so the kitchens differ while the pool is the same.
- Development: the prompt carries no RoboCasa-specific guidance. V10's library comes from earlier rollouts,
  whose tasks, splits and seeds a v10 submission must name.
- Success signal: the agent never learns the native verdict during an episode. Kinex-Sim's wait replies say
  only that the episode ended, never why.
- Budget: Kinex uses code, tools and model reasoning with an eight-hour wall limit, unlike a learned policy's
  inference or training budget.

## Scores

`kinex-eval summarize JOBS` reports independent results by agent and configuration. It retains task IDs and
seeds, and it refuses to score duplicate task/seed pairs. Its `robocasa365` section scores each split by the
mean task success over valid episodes, and the overall by weighting the splits 18/16/16 by task count
([`weighted_overall.py`](https://github.com/robocasa-benchmark/leaderboard/blob/main/scripts/weighted_overall.py)).
It writes the leaderboard's `atomic_seen_success`, `composite_seen_success` and `composite_unseen_success` only
for a complete cohort: all 50 tasks with the same number of episodes, every episode valid, no task/seed pair
twice, in the pretraining kitchens. Missing or invalid episodes stay visible.

## Prepare and inspect

```sh
kinex-sim prepare robocasa --project ../kinex-sim  # skip if already prepared
make sim-robocasa
make task01
kinex-eval list task01
kinex-eval run task01 -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

Generation produces directories such as `01-close-blender-lid-seed-1000` through
`50-weigh-ingredients-seed-1049`. Rebuild affected images and regenerate task01
after updating the harness.
Before a paid run, freeze the model, endpoint, reasoning effort, service tier,
request limits, effective source and image identities, and worker allocation.
Perform a native smoke test and inspect initialized language, scene evidence,
termination and recordings. Measure wall time and cost per episode on a pilot. A held episode's verifier runs
the rest of its horizon: about five minutes for 4,350 steps at the ~15 steps/s one RoboCasa episode reaches with
its cameras. CPU contract tests do not establish native success.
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
