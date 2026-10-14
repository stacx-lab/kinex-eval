# Native control budgets

Benchmark version **`0.10.3-native-steps`** uses the family budgets below.
LIBERO uses 600 agent actions; RoboTwin uses the official per-task integers
under RoboEnv accounting. RoboCasa uses 300 seconds of control; RoboDojo and
SIMPLE use 75 seconds of control.
All **164 catalog tasks** are selected by default and have explicit budgets.

| Family | Tasks | Budget in current RoboEnv units | Basis |
|---|---:|---:|---|
| task01 / RoboCasa | 10 | 6,000 | Benchmark override: 300 × 20 Hz |
| task02 / LIBERO | 40 | 605 | 600 agent steps plus five charged initialization steps |
| task03 / RoboTwin | 50 | 400–1,700 | Official per-task integers, without conversion |
| task04 / RoboDojo | 42 | 1,875 | Benchmark override: 75 × 25 Hz |
| task05 / BEHAVIOR | 10 | 5,867–39,090 | Official evaluator formula and released human statistics |
| task06 / SIMPLE G1 | 12 | 3,750 | Benchmark override: 75 × 50 Hz |

These are control intervals or action frames, not model turns, tool calls, or
physics substeps. Each manifest's `protocol.task_step_limits` and each catalog
YAML's `backend_kwargs.max_steps` freeze the integer budgets.
`environment.max_steps` is the family maximum fallback; every catalog task has
an explicit override. Preparation propagates the effective limit into the
episode YAML, coordinator, verifier protocol, and public agent instructions.

The protocol uses one episode per selected task, default seed **0** with explicit
per-task overrides in the manifests, stepped execution, native stop-on-success,
spectator recording, and an independent
**28,800-second** agent wall timeout. LIBERO retains initial-state index **0**;
BEHAVIOR retains training instance **0**. No runtime, initialization procedure,
success predicate, task instruction, or RoboEnv source is changed by these
definitions. Matching horizons does not reproduce a full leaderboard's
controllers, observations, seeds, instances, or trial count.

## RoboCasa

All ten tasks use **300 × control frequency** steps. RoboEnv runs this family
at 20 Hz, giving **6,000 steps per task**. This uniform benchmark budget replaces
the earlier task-specific registry horizons and three estimates. Historical
runs retain their recorded limits.

## LIBERO

Use the original [LIBERO evaluation configuration at `8f1084e`](https://github.com/Lifelong-Robot-Learning/LIBERO/blob/8f1084e3132a39270c3a13ebe37270a43ece2a01/libero/configs/eval/default.yaml),
which specifies 600 action steps, as the horizon reference for all four suites.

| Positions | Suite | Agent steps | Charged initialization | Total limit |
|---|---|---:|---:|---:|
| 01–10 | Long (`libero_10`) | 600 | 5 | 605 |
| 11–20 | Spatial | 600 | 5 | 605 |
| 21–30 | Object | 600 | 5 | 605 |
| 31–40 | Goal | 600 | 5 | 605 |

Current RoboEnv charges five initialization steps at 20 Hz. Adding five to the
limit preserves the intended agent allowance without changing its accounting.
Public action steps equal the raw used steps minus five, floored at zero;
unavailable counts remain unavailable. Public limits similarly exclude the five
initialization steps, so the current budget is displayed as 600. Raw verifier
counts and measured protocols remain unchanged. Historical episodes use their
own recorded limits rather than the current default. This adopts the original
LIBERO horizon without changing RoboEnv's initialization or controller.

## RoboTwin

Source: [native per-task limits at `ea8b211`](https://github.com/RoboTwin-Platform/RoboTwin/blob/ea8b21121ebb3cd201ff5b3fe361944ac94eda3f/env_cfg/task_config/_eval_step_limit.yml)
and the [native action implementation](https://github.com/RoboTwin-Platform/RoboTwin/blob/ea8b21121ebb3cd201ff5b3fe361944ac94eda3f/envs/_base_task.py).
For native policy-action limit `H`, configure **`max_steps = H`**.

Native `take_action()` counts once per policy action and executes a variable
number of 250 Hz physics ticks through trajectory interpolation. Current
RoboEnv charges one action frame per ten physics ticks: 0.04 seconds at 25 Hz.
This benchmark uses the same per-task integers under unchanged RoboEnv execution,
giving 16–68 seconds of control. Equal integer limits do not establish equivalent
native policy-action duration. No conversion factor is applied.
Seed substitution stays disabled; the
existing expert prepass remains initialization, outside agent evaluation.

Positions cover all 50 tasks; names are in the [manifest](../tasks/task03/manifest.yaml).

| Native `H` | Current frame limit | Catalog positions |
|---:|---:|---|
| 400 | 400 | 10, 11, 12, 14, 15, 17, 19, 20, 21, 22, 25, 26, 27, 28, 34, 36, 37, 39, 40, 41, 43, 44, 49, 50 |
| 500 | 500 | 04, 30, 31, 35, 42 |
| 600 | 600 | 02, 16, 18 |
| 700 | 700 | 08, 23, 29, 32, 38, 45, 46 |
| 800 | 800 | 01, 33, 47 |
| 900 | 900 | 07, 48 |
| 1,200 | 1,200 | 05, 06, 09, 13 |
| 1,500 | 1,500 | 24 |
| 1,700 | 1,700 | 03 |

## RoboDojo

All 42 catalog tasks use **75 × control frequency** action frames. The pinned
ARX X5 configuration in `env_cfg/arx_x5.yml` declares `observation.collect_freq: 25`,
so each task receives **1,875 steps**. This benchmark override replaces the native
per-task `step_lim`; it is not a claim about the upstream evaluation protocol.
The explicit budget reaches both the RoboEnv owner and native EvalEnv counters.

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

All twelve tasks use **75 × control frequency** steps. The current control
interval is 0.02 seconds (50 Hz), giving **3,750 steps per task**. Standing
initialization remains outside the budget. This benchmark override replaces
the earlier 450–1,200-step task horizons; it does not change the controller,
native predicates, or simulation cadence.

## Execution and publication

Idle model reasoning does not advance physics in stepped mode. Native success,
native failure, explicit stop, or budget exhaustion can end an episode early.
An accepted device write does not establish completion. Report native outcomes,
execution errors, evidence validity, usage, and recording status separately.

Historical runs and prepared packages retain their original budgets. Regenerate
task packages and task/agent images before evaluation; check the effective
episode YAML, coordinator/verifier limits, and source/image identities. This
source change does not rebuild deployments or run GPU/model evaluations.

## Publication

Results for `0.10.3-native-steps` belong to **Kinex Benchmark (Native Control Budget)**:

- [Space](https://huggingface.co/spaces/RLE-Bench/kinex-benchmark-native-control-budget)
- [Dataset](https://huggingface.co/datasets/RLE-Bench/kinex-benchmark-native-control-budget)

Publish only when authorized. Keep these results separate from
`RLE-Bench/kinex-benchmark` and preserve previous publications and raw evidence.
Retain the effective source commits, manifests, task selection, seeds/instances,
generated protocols, image identities and integer budgets with each run. Include
native verdicts, evidence links, original recording manifests/videos, agent
sessions and usage; report missing evidence or recording loss explicitly.

For LIBERO, display each recorded episode's own raw count and limit minus five
initialization steps, flooring used steps at zero and preserving unavailable
values. Apply this consistently in task lists, episode views and CSV exports;
retain raw counters in exports and leave verifier evidence unchanged.

Label RoboTwin's integer-limit accounting and the RoboCasa/RoboDojo/SIMPLE
control-time overrides as described above. A different selection or budget needs
its own effective protocol record. Historical results retain their recorded
limits and must not be relabeled as this version.

## RoboBridge counterparts

Task08–10 use version `0.10.3-robobridge` and main’s task02–04 selection, goals,
seeds and one-episode protocol. Task08 allows 600 native actions with no five-step
initialization offset; task09 retains the 400–1,700 per-task limits; task10 retains
1,875. Native RoboTwin counts policy trajectory executions. These distinct
provider results must retain their own protocol identity. See [native integration](robobridge.md).
