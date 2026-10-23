# Control budgets

Six simulator families (164 tasks) use native control-step budgets. The 20 T2 tasks
in task11 default to realtime execution with a one-hour wall deadline and no
frame cap; their optional stepped protocol allows 18,000 frames at 50 Hz.
T2's 100 standing initialization frames are outside that budget. Keep the
two T2 protocol versions separate when reporting results.
A **control step** is one
counted advance of simulation at the family's control frequency. Model turns,
tool calls and physics substeps are counted separately.

| Family | Tasks | Control budget (control steps) | Control frequency |
|---|---:|---:|---:|
| RoboCasa | 10 | 6,000 | 20 Hz |
| LIBERO | 40 | 600 | 20 Hz |
| RoboTwin | 50 | 400–1,700 | 25 Hz |
| RoboDojo | 42 | 1,875 | 25 Hz |
| BEHAVIOR | 10 | 5,867–39,090 | 30 Hz |
| SIMPLE G1 | 12 | 3,750 | 50 Hz |

LIBERO's budget excludes five initialization control steps; its total runtime
limit is 605. All other rows show the runtime limit directly.

The protocol uses one episode per task, default seed **0** with per-task
exceptions in the manifests, stepped execution, stop on native success,
spectator recording and an **eight-hour** agent wall limit. LIBERO uses
initial-state index **0**; BEHAVIOR uses training instance **0**.
See [fixed evaluation seeds](task-seeds.md) for the LIBERO, RoboTwin and RoboDojo
defaults, including the three RoboTwin tasks with different seeds by provider.

Limits are recorded in each manifest's `protocol.task_step_limits` and each
catalog task's `backend_kwargs.max_steps`. `environment.max_steps` supplies the
family fallback. Preparation includes the effective limits in the task package
and agent instructions. The sections below describe each budget's basis;
matching a horizon alone does not reproduce an upstream evaluation's controller,
observations, seeds, instances or trial count.

## RoboCasa

Each task has **6,000 control steps at 20 Hz**, corresponding to **300 seconds**
of simulation time. This is a uniform benchmark budget.

## LIBERO

Use the original [LIBERO evaluation configuration at `8f1084e`](https://github.com/Lifelong-Robot-Learning/LIBERO/blob/8f1084e3132a39270c3a13ebe37270a43ece2a01/libero/configs/eval/default.yaml),
which specifies 600 action steps, as the horizon reference for all four suites.

| Positions | Suite | Agent control steps | Initialization control steps | Runtime limit |
|---|---|---:|---:|---:|
| 01–10 | Long (`libero_10`) | 600 | 5 | 605 |
| 11–20 | Spatial | 600 | 5 | 605 |
| 21–30 | Object | 600 | 5 | 605 |
| 31–40 | Goal | 600 | 5 | 605 |

RoboEnv counts five initialization control steps at 20 Hz. The runtime limit
of 605 leaves **600 control steps** for the agent. Displayed usage and limits
exclude initialization: subtract five from the raw counters, flooring usage at
zero and preserving unavailable values. Raw verifier evidence retains the full
counts. Apply this convention consistently in task lists, episode views and
exports, and retain raw counters alongside displayed values.

## RoboTwin

Source: [native per-task limits at `ea8b211`](https://github.com/RoboTwin-Platform/RoboTwin/blob/ea8b21121ebb3cd201ff5b3fe361944ac94eda3f/env_cfg/task_config/_eval_step_limit.yml)
and the [native action implementation](https://github.com/RoboTwin-Platform/RoboTwin/blob/ea8b21121ebb3cd201ff5b3fe361944ac94eda3f/envs/_base_task.py).
Each task uses its upstream limit `H` as the benchmark control-step limit:
**`max_steps = H`**.

The native evaluator counts policy actions, each of which can execute a variable
number of 250 Hz physics substeps through trajectory interpolation. RoboEnv
counts one control step per ten physics substeps: 0.04 seconds at 25 Hz. The
benchmark limits therefore allow **16–68 seconds** of simulation time. The same
numeric limit does not imply the same duration as native policy actions.

Seed substitution is disabled. The native expert prepass is initialization,
outside the agent's control budget and measured result.

Positions cover all 50 tasks; names are in the [manifest](../tasks/task03/manifest.yaml).

| Upstream limit `H` | Control budget (control steps) | Catalog positions |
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

Each task has **1,875 control steps at 25 Hz**, corresponding to **75 seconds**
of simulation time. The ARX X5 configuration in `env_cfg/arx_x5.yml` sets
`observation.collect_freq: 25`. This benchmark budget applies to both RoboEnv
and the native evaluator; it differs from the upstream per-task limits.

## BEHAVIOR

The [official evaluator at `a8247a8`](https://github.com/StanfordVL/BEHAVIOR-1K/blob/a8247a8cc1633fe1ca0cc66aa07243d46c64f155/OmniGibson/omnigibson/eval/evaluator.py)
uses **`int(1.5 * mean_human_episode_length)`** by default. Apply it to each
activity's released statistics at 30 Hz to obtain the control-step budget.

| Position | Activity | Mean human length (control steps) | Control budget (control steps) |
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
Tasks use released training instance 0 and physical grasping. This selection
differs from the challenge's held-out evaluation split.

## SIMPLE G1

Each task has **3,750 control steps at 50 Hz**, corresponding to **75 seconds**
of simulation time. Standing initialization is outside the control budget.
This is a benchmark budget for RoboEnv's metric WBC control interface; it does
not reproduce the full SIMPLE policy-evaluation protocol.

## Episode completion

Idle model reasoning does not advance physics in stepped mode. Native success,
native failure, explicit stop or budget exhaustion can end an episode early.
An accepted device write does not establish completion. Results distinguish
native outcomes, execution errors, evidence validity, usage and recording status.

## Publication

Results for this protocol are available in **Kinex Benchmark (Native Control Budget)**:

- [Results and videos](https://huggingface.co/spaces/RLE-Bench/kinex-benchmark-native-control-budget)
- [Dataset and evidence](https://huggingface.co/datasets/RLE-Bench/kinex-benchmark-native-control-budget)

Each result records its effective protocol, task selection, seeds and instances,
source and image identities, and control budgets. Native verdicts, evidence,
recordings, agent sessions and usage are reported separately. Missing evidence
or incomplete recordings must remain visible.

Compare results using their recorded protocols. Runs with different selections,
controllers or budgets are separate evaluation settings; historical results
retain their recorded limits.

## RoboBridge counterparts

Task08–10 use version `0.10.4-robobridge` with task02–04's selection, goals and
one-episode protocol. Seeds are fixed per provider; three RoboTwin tasks differ,
as listed in [evaluation seeds](task-seeds.md). Task08 allows 600 native actions
with no five-step initialization offset; task09 retains the 400–1,700 per-task
limits; task10 retains 1,875. RoboBridge RoboTwin actions are fixed 25 Hz
joint-target intervals, as in task03. These provider results retain their own
protocol identity. See [native integration](robobridge.md).
