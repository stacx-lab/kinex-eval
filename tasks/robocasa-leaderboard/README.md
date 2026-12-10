# RoboCasa365 leaderboard

The [RoboCasa365 leaderboard](https://robocasa.ai/leaderboard.html) ranks upstream's
[multi-task learning](https://robocasa.ai/docs/build/html/benchmarking/multitask_learning.html) evaluation. This
family runs that evaluation with Kinex on Kinex-Sim. Its [catalog](catalog/) is [task01](../task01/README.md)'s: the
50 `TARGET_TASKS` in official group and task order, with the same native horizons.

| Setting | Value |
|---|---|
| Tasks | 50: Atomic-Seen 18, Composite-Seen 16, Composite-Unseen 16 |
| Episodes | 50 per task, seeds **1000–1049**, **2,500** in total, each a separate Harbor task and session |
| Kitchens | `pretrain`: layouts 11–60 × styles 11–60 with pretraining objects, native sampling per seed |
| Horizon | The registry horizon, Kinex-Sim's catalog step limit: 450–4,350 control steps at 20 Hz |
| Success | Native `_check_success()` at the first step it holds (stop-on-success); binary |
| RoboCasa | [`8471065f`](https://github.com/robocasa/robocasa/tree/8471065f52d088a0070d310c0d6ed599d099089e), 1.0.1 with PrepareCoffee's corrected check ([6c8ab79f](https://github.com/robocasa/robocasa/commit/6c8ab79f)) |
| Memory | None across episodes: no feedback, no retained workspace |
| Wall limit | Eight hours per episode |

Seeds 1000–1049 share none of the seeds earlier RoboCasa runs used: task01's 20–21 and the 0–4 of
protocols 0.14.0 and 0.15.0. `build.py` refuses a prepared simulator whose RoboCasa revision is not `8471065f`.

## An episode runs to its end

Upstream's evaluation steps every episode until success or the horizon. An agent here may end its session
earlier: the robot then keeps its last commands and goals, and the owner advances the world to the step limit or
the first success. The prompt says so. An episode that Kinex-Sim stops before its end is invalid.

## Configurations

The manifest selects none, so episodes run Kinex-Sim's default RoboCasa rig, `basic`, as task01 does.
`kinex-eval run robocasa-leaderboard ... --sim-config v10` runs the same episodes with library V10 as a separate
cohort.

## Scores

`kinex-eval summarize JOBS` adds a `robocasa365` section per agent, configuration and kitchen split: each split's
mean task success over valid episodes and the overall mean weighted 18/16/16 by tasks
([`weighted_overall.py`](https://github.com/robocasa-benchmark/leaderboard/blob/main/scripts/weighted_overall.py)).
It writes the leaderboard's `atomic_seen_success`, `composite_seen_success` and `composite_unseen_success` only
for a complete cohort: all 50 tasks with the same number of episodes, every episode valid, no task/seed pair
twice, in the pretraining kitchens.

## Differences to disclose

The leaderboard's agentic track accepts agents without a base policy whose inputs are policy observations. A
submission states where this protocol differs:

- Control: `basic` commands absolute joint targets through robosuite's `JOINT_POSITION` controller, not the
  default composite controller's `OSC_POSE` arm.
- Observation: the three 256×256 cameras carry registered depth as well as RGB.
- Episodes: each seed builds a fresh environment. Upstream's reference script resets one environment 50 times
  from seed 7, so the kitchens differ while the pool is the same.
- Development: the RoboCasa prompt was written on task01's target-split episodes. V10's library comes from
  earlier rollouts, whose tasks, splits and seeds a v10 submission must name.
- Success signal: the agent must not learn the native verdict during an episode. The prompt assumes Kinex-Sim's
  wait replies say only that the episode ended. Kinex-Sim `main` still names the reason, and its change is
  pending.

## Prepare and run

```sh
kinex-sim prepare robocasa        # a Kinex-Sim that pins RoboCasa 8471065f
make sim-robocasa
make robocasa-leaderboard
kinex-eval list robocasa-leaderboard
kinex-eval run robocasa-leaderboard -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

Generation produces `01-close-blender-lid-seed-1000` through `50-weigh-ingredients-seed-1049`. Before a full run,
freeze the model, endpoint, reasoning effort, images and seeds, and run a pilot to measure wall time and cost per
episode. A held episode's verifier runs the rest of its horizon: about five minutes for 4,350 steps at the
~15 steps/s one RoboCasa episode reaches with its cameras.
