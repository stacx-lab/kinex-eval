# Native control budgets

Benchmark version **`0.10.3-native-steps`** replaces the uniform 300/600-second
limits with the family horizons below. Most use native evaluation sources;
RoboDojo uses an explicit 72-second control budget. The default
selection contains **154 tasks**. All **177 catalog entries** retain explicit
control budgets; the 12 RoboDojo random variants are excluded, and BEHAVIOR
and RoboBallet are temporarily paused.

| Family | Selected / catalog | Budget in current RoboEnv units | Basis |
|---|---:|---:|---|
| task01 / RoboCasa | 10 / 10 | 1,200–7,200 | Seven official registry horizons; three estimates |
| task02 / LIBERO | 40 / 40 | 225 / 285 / 305 / 525 | OpenVLA suite horizons plus five charged initialization steps |
| task03 / RoboTwin | 50 / 50 | 2,000–8,500 | Five current action frames per native policy-action limit |
| task04 / RoboDojo | 42 / 54 | 1,800 | Benchmark override: 72 × 25 Hz |
| task05 / BEHAVIOR | 0 / 10 | 5,867–39,090 | Official evaluator formula and released human statistics |
| task06 / SIMPLE G1 | 12 / 12 | 450–1,200 | Standard evaluation CLI task metadata horizons |
| task07 / RoboBallet eight-arm | 0 / 1 | 420 | Existing fixed native horizon |

These are control intervals or action frames, not model turns, tool calls, or
physics substeps. Each manifest's `protocol.task_step_limits` and each catalog
YAML's `backend_kwargs.max_steps` freeze the integer budgets.
`environment.max_steps` is the family maximum fallback; every catalog task has
an explicit override. Preparation propagates the effective limit into the
episode YAML, coordinator, verifier protocol, and public agent instructions.

The protocol retains one episode per selected task, seed **0**, stepped
execution, native stop-on-success, spectator recording, and an independent
**28,800-second** agent wall timeout. LIBERO retains initial-state index **0**;
BEHAVIOR retains training instance **0**. No runtime, initialization procedure,
success predicate, task instruction, or RoboEnv source is changed by these
definitions. Matching horizons does not reproduce a full leaderboard's
controllers, observations, seeds, instances, or trial count.

## RoboCasa

Source: the [official registry at `456174f`](https://github.com/robocasa/robocasa/blob/456174f62b89b8fca99eaaf33949c29fec9cfc2a/robocasa/utils/dataset_registry.py).
The seven available horizons already include its version adjustment; do not
multiply them by 1.5 again. Current RoboEnv runs at 20 Hz.

| Position | Native task | Steps | Status |
|---|---|---:|---|
| 01 | `LoadCondimentsInFridge` | 3,000 | Official registry |
| 02 | `FilterMicrowavableItem` | 1,650 | Official registry |
| 03 | `StoreDumplings` | 3,750 | Official registry |
| 04 | `DivideBuffetTrays` | 7,200 | Official registry |
| 05 | `MakeCheesecakeFilling` | 3,150 | Estimated |
| 06 | `MultistepSteaming` | 3,450 | Official registry |
| 07 | `ScalePortioning` | 2,100 | Official registry |
| 08 | `ScrubCuttingBoard` | 1,200 | Official registry |
| 09 | `PrepareVeggieDip` | 3,000 | Estimated |
| 10 | `PrepareVegetableRoasting` | 1,650 | Estimated |

The pinned registry has no horizons for these three tasks. Their fixed
estimates use the closest available task structures:

- `MakeCheesecakeFilling`: `MixCakeFrosting` (2,550) plus 600 steps for the extra
  ingredient transfer, giving 3,150.
- `PrepareVeggieDip`: `BlendMarinade` (3,000), with similar fridge-to-blender
  transfers and lid/appliance handling.
- `PrepareVegetableRoasting`: `WashFish` (1,350) plus 300 steps for vegetable
  handling, giving 1,650.

These are benchmark estimates, not disclosed official limits. Fix them before
evaluation and label them as estimates in published results.

## LIBERO

Use the widely adopted [OpenVLA evaluator at `c8f03f4`](https://github.com/openvla/openvla/blob/c8f03f48af692657d3060c19588038c7220e9af9/experiments/robot/libero/run_libero_eval.py)
as the horizon reference.

| Positions | Suite | Agent steps | Charged initialization | Total limit |
|---|---|---:|---:|---:|
| 01–10 | Long (`libero_10`) | 520 | 5 | 525 |
| 11–20 | Spatial | 220 | 5 | 225 |
| 21–30 | Object | 280 | 5 | 285 |
| 31–40 | Goal | 300 | 5 | 305 |

Current RoboEnv charges five initialization steps at 20 Hz. Adding five to the
limit preserves the intended agent allowance without changing its accounting.
OpenVLA separately waits ten steps; this benchmark retains RoboEnv's existing
five-step initialization. It adopts the action horizons, not all of OpenVLA's
evaluation settings.

## RoboTwin

Source: [native per-task limits at `ea8b211`](https://github.com/RoboTwin-Platform/RoboTwin/blob/ea8b21121ebb3cd201ff5b3fe361944ac94eda3f/env_cfg/task_config/_eval_step_limit.yml)
and the [native action implementation](https://github.com/RoboTwin-Platform/RoboTwin/blob/ea8b21121ebb3cd201ff5b3fe361944ac94eda3f/envs/_base_task.py).
For native policy-action limit `H`, configure **`max_steps = 5 * H`**.

Native `take_action()` counts once per policy action and executes a variable
number of 250 Hz physics ticks through trajectory interpolation. Current
RoboEnv charges one action frame per ten physics ticks: 0.04 seconds at 25 Hz.
The native integer therefore cannot be copied directly.

The factor five assigns 0.2 seconds per native policy action, using the native
interpolation fallback of 50 physics ticks as a reference duration. It also
leaves more time than the clean demonstration sampling interval of 15 ticks
(0.06 seconds). Neither is a measured average or upper bound on policy-action
duration. This is a deliberately permissive engineering approximation, not a
calibrated conversion or exact equivalence. Current RoboEnv accepts the explicit
frame limits without counting changes. Seed substitution stays disabled; the
existing expert prepass remains initialization, outside agent evaluation.

Positions cover all 50 tasks; names are in the [manifest](../tasks/task03/manifest.yaml).

| Native `H` | Current frame limit | Catalog positions |
|---:|---:|---|
| 400 | 2,000 | 10, 11, 12, 14, 15, 17, 19, 20, 21, 22, 25, 26, 27, 28, 34, 36, 37, 39, 40, 41, 43, 44, 49, 50 |
| 500 | 2,500 | 04, 30, 31, 35, 42 |
| 600 | 3,000 | 02, 16, 18 |
| 700 | 3,500 | 08, 23, 29, 32, 38, 45, 46 |
| 800 | 4,000 | 01, 33, 47 |
| 900 | 4,500 | 07, 48 |
| 1,200 | 6,000 | 05, 06, 09, 13 |
| 1,500 | 7,500 | 24 |
| 1,700 | 8,500 | 03 |

## RoboDojo

All 54 catalog tasks use **72 × control frequency** action frames. The pinned
ARX X5 configuration in `env_cfg/arx_x5.yml` declares `observation.collect_freq: 25`,
so each task receives **1,800 steps**. This benchmark override replaces the native
per-task `step_lim`; it is not a claim about the upstream evaluation protocol.
The explicit budget reaches both the RoboEnv owner and native EvalEnv counters.

The default manifest selects **42 ordinary tasks** and excludes all 12 `_random`
variants. All 54 catalog tasks retain the same 1,800-step budget.

## BEHAVIOR

The [official evaluator at `a8247a8`](https://github.com/StanfordVL/BEHAVIOR-1K/blob/a8247a8cc1633fe1ca0cc66aa07243d46c64f155/OmniGibson/omnigibson/eval/evaluator.py)
uses **`int(1.5 * mean_human_episode_length)`** by default. Apply it to each
activity's released statistics at the existing 30 Hz action cadence.

| Position | Activity | Mean human length | Steps |
|---|---|---:|---:|
| 01 | `assembling_gift_baskets` | 26,060.055 | 39,090 |
| 02 | `can_meat` | 11,847.075 | 17,770 |
| 03 | `moving_boxes_to_storage` | 14,596.225 | 21,894 |
| 04 | `clean_up_your_desk` | 21,417.875 | 32,126 |
| 05 | `setting_the_fire` | 9,118.13 | 13,677 |
| 06 | `clean_a_trumpet` | 5,307.16 | 7,960 |
| 07 | `slicing_vegetables` | 14,844.94 | 22,267 |
| 08 | `freeze_pies` | 12,455.23 | 18,682 |
| 09 | `spraying_for_bugs` | 6,479.475 | 9,719 |
| 10 | `attach_a_camera_to_a_tripod` | 3,911.575 | 5,867 |

Statistics provenance: [challenge task-instance archive at
`9f0d57d`](https://huggingface.co/datasets/behavior-1k/zipped-datasets/blob/9f0d57d465726976ed98138d3f8b8ca3e2186775/2026-challenge-task-instances.zip),
extracted `metadata/task.jsonl`, SHA-256
`7dbb5f7f00a2e06c693dfbb3045e5c28e627b6179e775f1ad93ca4b61f08e6dc`.
The released training instance 0 and physical grasping remain in use; this does
not reproduce the challenge's held-out evaluation split.

## SIMPLE G1

Use the standard [evaluation CLI at `6d10628`](https://github.com/physical-superintelligence-lab/SIMPLE/blob/6d10628794d9c7de4596b4f2afb2c054a637c2bc/src/simple/cli/eval.py)
and fixed horizons in its [G1 teleoperation task metadata](https://github.com/physical-superintelligence-lab/SIMPLE/tree/6d10628794d9c7de4596b4f2afb2c054a637c2bc/src/simple/tasks).

| Position | Task | Steps |
|---|---|---:|
| 01 | `xmove-pick` | 800 |
| 02 | `transfer-between-tables` | 1,200 |
| 03 | `bend-pick` | 800 |
| 04 | `bend-pick-and-place` | 800 |
| 05 | `bend-handover` | 800 |
| 06 | `handover` | 800 |
| 07 | `pick-and-place-and-hug-container` | 1,000 |
| 08 | `close-door` | 450 |
| 09 | `open-oven` | 1,000 |
| 10 | `open-faucet` | 1,000 |
| 11 | `push-office-chair` | 800 |
| 12 | `open-trash-can` | 800 |

Current control intervals are 0.02 seconds (50 Hz); standing initialization is
outside the budget. The RoboEnv integration and controller remain unchanged.
These limits adopt standard task metadata, not the separate SONIC evaluator's
demonstration-dependent `max(2 * demo_length, 1500)` rule or the generic API's
15,000-step default. They align the fixed horizon only, not the full SIMPLE
policy-evaluation protocol.

## RoboBallet eight-arm

Keep **420 frames at 10 Hz**: 42 seconds covering 40 targets and the home-return
allowance. The original asset is pinned through the [RoboBallet release](https://doi.org/10.5281/zenodo.16546403).
The current adaptation, target set 1, initialization, and predicates remain
unchanged. See [task07](../tasks/task07/README.md) for adaptation limits.

## Execution and publication

Idle model reasoning does not advance physics in stepped mode. Native success,
native failure, explicit stop, or budget exhaustion can end an episode early.
An accepted device write does not establish completion. Report native outcomes,
execution errors, evidence validity, usage, and recording status separately.

Historical runs and prepared packages retain their original budgets. Regenerate
task packages and task/agent images before evaluation; check the effective
episode YAML, coordinator/verifier limits, and source/image identities. This
source change does not rebuild deployments or run GPU/model evaluations.

Results belong in the dedicated **Kinex Benchmark (Native Control Budget)**
Space and paired Dataset, to be created when requested. Follow the
[publication destination policy](native-budget-publication.md).
