# Control budgets

Five simulator families (192 tasks) use native control-step budgets. A **control
step** is one counted advance of simulation at the family's control frequency.
Model turns, tool calls and physics substeps are counted separately.

| Family | Tasks | Control budget (control steps) | Control frequency |
|---|---:|---:|---:|
| RoboCasa | 50 | 450–4,350 | 20 Hz |
| LIBERO | 40 | 600 | 20 Hz |
| RoboTwin | 50 | 400–1,700 | 25 Hz |
| RoboDojo | 42 | 1,875 (task04, unmaintained) | 25 Hz |
| BEHAVIOR | 10 | 5,868–39,091 | 30 Hz |

Each row shows the native limit that kinex-sim enforces. task04's uniform 1,875-step
budget differs from RoboDojo's native limits, which kinex-sim's catalog states; it
predates catalog limits and does not prepare. LIBERO's five
initialization intervals are outside its budget.

RoboCasa uses five independent episodes per task with seeds **0–4**. The other
standard families use one episode per task, default seed **0** with per-task
exceptions in the manifests. All use stepped execution, stop on native success,
spectator recording and an **eight-hour** agent wall limit. LIBERO uses
initial-state index **0**; a BEHAVIOR seed selects a public test instance.
See [fixed evaluation seeds](task-seeds.md).

Limits are kinex-sim's: each catalog task's `max_steps` in
`simulators/<sim>/tasks.toml`, which `kinex-sim tasks list --json` lists. Manifests state
none. Preparation copies the catalog and includes the effective limits in the task package
and agent instructions; kinex-sim enforces them and `kinex-sim describe` reports them. The sections below describe each budget's basis;
matching a horizon alone does not reproduce an upstream evaluation's controller,
observations, seeds, instances or trial count.

## RoboCasa

The 50 official evaluation tasks use their per-task registry horizons at
[RoboCasa `456174f6`](https://github.com/robocasa/robocasa/blob/456174f62b89b8fca99eaaf33949c29fec9cfc2a/robocasa/utils/dataset_registry.py):
**450–4,350 control steps at 20 Hz**, or **22.5–217.5 seconds** of simulation.
These are the values returned by upstream `get_task_horizon`; do not multiply
them by 1.5 again. See the [task list and protocol](../tasks/task01/README.md).
The former ten-task, uniform 6,000-step setting remains a different protocol.

## LIBERO

Use the original [LIBERO evaluation configuration at `8f1084e`](https://github.com/Lifelong-Robot-Learning/LIBERO/blob/8f1084e3132a39270c3a13ebe37270a43ece2a01/libero/configs/eval/default.yaml),
which specifies 600 action steps, as the horizon reference for all four suites.

Each task has **600 control steps at 20 Hz**. kinex-sim starts from official
initial state 0 and holds the initial pose for five native initialization
intervals before the agent's budget begins; the verifier checks that record.
Results under earlier RoboEnv protocols counted those five steps in a 605-step
runtime limit and retain that convention.

## RoboTwin

Source: [native per-task limits at `ea8b211`](https://github.com/RoboTwin-Platform/RoboTwin/blob/ea8b21121ebb3cd201ff5b3fe361944ac94eda3f/env_cfg/task_config/_eval_step_limit.yml)
and the [native action implementation](https://github.com/RoboTwin-Platform/RoboTwin/blob/ea8b21121ebb3cd201ff5b3fe361944ac94eda3f/envs/_base_task.py).
Each task uses its upstream limit `H` as the benchmark control-step limit:
**`max_steps = H`**.

The native evaluator counts policy actions, each of which can execute a variable
number of 250 Hz physics substeps through trajectory interpolation. kinex-sim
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
`observation.collect_freq: 25`. This benchmark budget differs from the upstream
per-task limits.

The separate [task06 OpenRUA protocol](../tasks/task06/README.md) uses the native
per-task `step_lim`: **200–1,900 steps at 25 Hz**, or 8–76 seconds of simulation.
One counted action runs ten 250 Hz physics substeps. This alignment and all
54 base/variant budgets were verified offline against the two pinned native
source revisions; task06 adds no startup frequency or native-budget checks.

## BEHAVIOR

The [official evaluator at `a8247a8`](https://github.com/StanfordVL/BEHAVIOR-1K/blob/a8247a8cc1633fe1ca0cc66aa07243d46c64f155/OmniGibson/omnigibson/eval/evaluator.py)
uses **`int(1.5 * mean_human_episode_length)`** as its `Timeout`. The `Timeout` checks
the step count before counting the step, so an episode ends on the step after it: the
control-step budget, kinex-sim's catalog `max_steps`, is the timeout plus one. Since
`0.14.0-kinex-sim` task05 counts that last step; earlier results used the timeout itself.

| Position | Activity | Mean human length (control steps) | Timeout | Control budget (control steps) |
|---|---|---:|---:|---:|
| 01 | `assembling_gift_baskets` | 26,060.055 | 39,090 | 39,091 |
| 02 | `can_meat` | 11,847.075 | 17,770 | 17,771 |
| 03 | `moving_boxes_to_storage` | 14,596.225 | 21,894 | 21,895 |
| 04 | `clean_up_your_desk` | 21,417.875 | 32,126 | 32,127 |
| 05 | `setting_the_fire` | 9,118.13 | 13,677 | 13,678 |
| 06 | `clean_a_trumpet` | 5,307.16 | 7,960 | 7,961 |
| 07 | `slicing_vegetables` | 14,844.94 | 22,267 | 22,268 |
| 08 | `freeze_pies` | 12,455.23 | 18,682 | 18,683 |
| 09 | `spraying_for_bugs` | 6,479.475 | 9,719 | 9,720 |
| 10 | `attach_a_camera_to_a_tripod` | 3,911.575 | 5,867 | 5,868 |

Statistics provenance: [challenge task-instance archive at
`9f0d57d`](https://huggingface.co/datasets/behavior-1k/zipped-datasets/blob/9f0d57d465726976ed98138d3f8b8ca3e2186775/2026-challenge-task-instances.zip),
extracted `metadata/task.jsonl`, SHA-256
`7dbb5f7f00a2e06c693dfbb3045e5c28e627b6179e775f1ad93ca4b61f08e6dc`.
kinex-sim loads public test instance `301 + seed % 20`, as the evaluator's
`load_batch` does; seed 0 selects instance 301. Results under earlier RoboEnv
protocols used released training instance 0 and are a different setting.

## Episode completion

Idle model reasoning does not advance physics in stepped mode. Native success,
native failure, explicit stop or budget exhaustion can end an episode early.
An accepted device write does not establish completion. Results distinguish
native outcomes, execution errors, evidence validity, usage and recording status.

## Publication

Publish new benchmark Spaces, datasets and result updates under
[stacx-lab](https://huggingface.co/stacx-lab). The
[RoboDojo Space](https://huggingface.co/spaces/stacx-lab/kinex-benchmark-robodojo-robocasa)
and [RoboCasa Space](https://huggingface.co/spaces/stacx-lab/kinex-benchmark-robocasa)
use the same [dataset](https://huggingface.co/datasets/stacx-lab/kinex-benchmark-robodojo-robocasa).
Each Space pins the revisions for its own protocol.

Historical `0.10.3-native-steps` results are archived in the
[Native Control Budget Space](https://huggingface.co/spaces/RLE-Bench/kinex-benchmark-native-control-budget)
and its [dataset](https://huggingface.co/datasets/RLE-Bench/kinex-benchmark-native-control-budget).

Each result records its effective protocol, task selection, seeds and instances,
source and image identities, and control budgets. Native verdicts, evidence,
recordings, agent sessions and usage are reported separately. Missing evidence
or incomplete recordings must remain visible. Runs with different selections,
controllers or budgets are separate evaluation settings; historical results
retain their recorded limits.
