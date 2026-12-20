# HandsOn

Task06 runs Kinex on [HandsOn](https://github.com/TsinghuaC3I/HandsOn) through Kinex-Sim.
It implements the [handson-eval-v1 trial and scoring rules](https://github.com/TsinghuaC3I/HandsOn/blob/main/leaderboard/README.md).
Core-50 has demonstrations. Transfer-16 is evaluation-only. Never use evaluation
outcomes for training, tuning, prompt edits or model selection.

| Plan | Core-50 trials per task | Transfer-16 trials per task | Total |
|---|---:|---:|---:|
| [zero_shot](manifest.yaml), default for prompted agents | 10 | 10 | 660 |
| [multi_task](multi_task.yaml) | 100 | 50 | 5,800 |
| [single_task](single_task.yaml) | 100 | — | 5,000 |

## Run

HandsOn bundles its assets in the upstream source prepared inside the simulator image.
Use an Isaac Sim 5.1 compatible GPU. No external asset mount is needed.

```sh
make sim-handson
make task06
kinex-eval run task06 --ids handson/t24-place-ball-in-bowl -m openai/MODEL -e openai/codex --dry-run
kinex-eval run task06 -m openai/MODEL -e openai/codex --device cuda:0 cuda:1 --name hands
kinex-eval summarize jobs/hands
```

Choose another plan at preparation with `make task06 ARGS="--config tasks/task06/multi_task.yaml"`
or `--config tasks/task06/single_task.yaml`. The plans change trial allocation. Kinex
uses the model selected for the run. For distinct single-task checkpoints, run each
Core task separately with `--ids` and its model. Reports keep separate runs separate.
Use one frozen system across zero-shot or multi-task trials. Zero-shot excludes
HandsOn training data.

The plans set no model-call budget. handson-eval-v1 fixes none: it only asks zero-shot
submissions to report theirs. The HandsOn team's 100-call budget for its own prompted
controllers counts `move_eef` calls, each planning up to 300 actions. That count is not
comparable to Kinex's, where every file read, skill load and command is a model call. To
set a budget, add a positive `evaluation.max_model_calls_per_trial` to a copy of the
manifest before preparation. Each request through Pi's agent stream then uses a call,
including retries. The run plan and each session's `provider-requests.jsonl` record the
budget, or `null` for none.

## Simulator configuration

Omit `--sim-config` to use the simulator's default devices. To select another
workspace, pass `--sim-config NAME` or set `environment.configuration` in a
custom manifest. The run option takes precedence. See
[Kinex-Sim's HandsOn documentation](https://github.com/stacx-lab/kinex-sim/blob/main/docs/handson.md)
for the available configurations. Kinex-Sim validates the name during episode
setup. A dry run only previews the request.

The run plan records the requested name. Resume with the same name even when
two aliases select the same devices. Each episode's `protocol.json` records the
configuration Kinex-Sim resolved. Reports mark all task06 runs experimental.
A trial schedule alone cannot establish leaderboard eligibility. Check the
selected workspace's training data and public observations before comparing
results with the official benchmark.

## Candidate selection and evidence

Generation creates one single-episode Harbor template per task. Use `kinex-eval run`
to schedule it. The runner parallelizes whole tasks across GPU slots. Within each
task it tries candidates in order from zero, up to twice the planned trial count.
Each attempt gets fresh containers, workspace and conversation. The simulator alone
mounts the attempt's `owner/` directory. The runner refuses simulator and Harbor
overrides that could change the schedule.

Kinex-Sim takes the **candidate index** as the seed for both setup and launch.
It derives the public seed from the native task name and index. This controls the
layout, setting, goal, camera jitter and instruction. The owner checks the public
seed at reset and the verifier checks it again at termination. Only the sampled
instruction goes into the generic prompt. The full language and setting receipts
stay in the private evidence archive.

A native `ResetRejected` during launch leaves an owner receipt and frees the trial
slot before the agent starts. Other errors retry the same candidate up to three
attempts total. A completed failure counts immediately. Repeat the same command
with the same job name to resume. Completed and rejected candidates are preserved.
A different plan, image, simulator configuration or agent configuration requires a new run.

`handson-plan.json` records the selection and `handson-summary.json` lists candidate
indices, public seeds, skipped resets, attempts and outcomes. `summarize` recomputes
scores from the run's evidence. The denominator for each task includes every planned
trial, including missing outcomes as failures. Core, Transfer and Overall are means
over tasks. A full Overall weights Core and Transfer by 50 and 16. Single-task has
only Core. Subset scores cover just the selected tasks.

## Device audit

The [official policy contract](https://github.com/TsinghuaC3I/HandsOn/blob/main/docs/custom_policy_integration.md)
uses right then left EEF52. Each side has a measured world palm position, rotation
vector and 20 finger positions. Actions are absolute in the same units.

| Interface | Kinex-Sim and task06 |
|---|---|
| Images | RGB8 head 854×480 and two wrists 848×480. Reading a new subscription captures the current step. Continuous subscriptions sample at 2 Hz. |
| State | Each arm's `pose_state` gives the measured palm relative to its arm base as xyz and xyzw. The fixed base transform maps it into world coordinates. Each hand's `joint_state` gives 20 finger positions in radians. |
| Actions | `pose_target` and `joint_target` are timed ROS trajectories sampled at 30 Hz. Kinex-Sim converts palm poses to world coordinates before native IK and guards, including the T10 lift guard. Five Transfer tasks hold the left side and expose it read-only. |
| Additional observations | The current default profiles also expose arm joint positions and camera calibration beyond EEF52. Task06 uses Kinex-Sim's public profiles and keeps reset owner-only. |
| Verdict | PhysX, catalog horizons of 222–7,200 control steps, native early success or failure. On an early agent return, the owner continues holding commands to the native end. |

**Leaderboard scope.** This is a Kinex-Sim evaluation. Its ROS trajectories,
timing controls and evidence format differ from the official synchronous EEF52
transport. Spectator recording is off by default. Even when enabled, spectator
video differs from the evaluator's three input streams. An official submission
requires the clean upstream evaluator, policy server, call logs and original
episode artifacts. These reports do not qualify as submission bundles.
