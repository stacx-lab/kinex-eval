# Control budgets

All three RoboTwin families use native control-step budgets. A **control step** is
one counted advance of simulation at the family's control frequency. Model turns,
tool calls and physics substeps are counted separately.

| Family | Tasks | Control budget (control steps) | Control frequency |
|---|---:|---:|---:|
| task01 RoboTwin 2.0 | 50 | 400–1,700 | 25 Hz |
| task02 RoboTwin 2.0 Hard | 50 | 400–1,700 | 25 Hz |
| task03 RoboTwin 2.0-Plus | 400 | 400–1,700 | 25 Hz |

The protocol uses one episode per task, default seed **0** with per-task
exceptions in the manifests, stepped execution, stop on native success,
spectator recording and an **eight-hour** agent wall limit. See
[fixed evaluation seeds](task-seeds.md).

Limits are recorded in each manifest's `protocol.task_step_limits` and each
catalog task's `backend_kwargs.max_steps`. `environment.max_steps` supplies the
family fallback. Preparation includes the effective limits in the task package
and agent instructions. Matching a horizon alone does not reproduce an upstream
evaluation's controller, observations, seeds or trial count.

## RoboTwin

Source: [native per-task limits at `ea8b211`](https://github.com/RoboTwin-Platform/RoboTwin/blob/ea8b21121ebb3cd201ff5b3fe361944ac94eda3f/env_cfg/task_config/_eval_step_limit.yml)
and the [native action implementation](https://github.com/RoboTwin-Platform/RoboTwin/blob/ea8b21121ebb3cd201ff5b3fe361944ac94eda3f/envs/_base_task.py).
Each task uses its upstream limit `H` as the benchmark control-step limit:
**`max_steps = H`**.

The native evaluator counts policy actions, each of which can execute a variable
number of 250 Hz physics substeps through trajectory interpolation. rosbridge
counts one control step per ten physics substeps: 0.04 seconds at 25 Hz. The
benchmark limits therefore allow **16–68 seconds** of simulation time. The same
numeric limit does not imply the same duration as native policy actions.

Seed substitution is disabled. The native expert prepass is initialization,
outside the agent's control budget and measured result.

Positions cover all 50 tasks; names are in the [manifest](../tasks/task01/manifest.yaml).
Task02 uses the same limits for its `-hard` counterparts, and task03 applies them
to every Plus configuration of a task.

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

## Episode completion

Idle model reasoning does not advance physics in stepped mode. Native success,
native failure, explicit stop or budget exhaustion can end an episode early.
An accepted device write does not establish completion. Results distinguish
native outcomes, execution errors, evidence validity, usage and recording status.

## Publication

Results for the `0.10.3-native-steps` manifests are available in **Kinex Benchmark (Native Control Budget)**:

- [Results and videos](https://huggingface.co/spaces/RLE-Bench/kinex-benchmark-native-control-budget)
- [Dataset and evidence](https://huggingface.co/datasets/RLE-Bench/kinex-benchmark-native-control-budget)

Each result records its effective protocol, task selection, seeds and instances,
source and image identities, and control budgets. Native verdicts, evidence,
recordings, agent sessions and usage are reported separately. Missing evidence
or incomplete recordings must remain visible.

Compare results using their recorded protocols. Runs with different selections,
controllers or budgets are separate evaluation settings; historical results
retain their recorded limits.
