# Task 08: LIBERO native control

All **40 LIBERO tasks** use RoboBridge with the same curated goals, ordering,
seed 0 and initial-state index 0 as task02. Each task has one episode, an
eight-hour agent wall limit and **600 OSC_POSE actions at 20 Hz**. RoboBridge does
not add RoboEnv's five initialization actions.

```sh
rlebench prepare-sim task08 --robobridge ../robobridge
rlebench prepare task08 --robobridge ../robobridge --kinex ../kinex
rlebench run task08 -a codex -m openai/MODEL --device cuda:0 --dry-run
```

Prepare the backend and required assets before building the simulator image.
Remove `--dry-run` to evaluate the prepared tasks. The [manifest](manifest.yaml)
and [catalog](catalog/) define the effective goals, seeds and budgets.

Agents receive native camera and proprioception observations, action descriptions
and calibration through the SDK/CLI. Owner evidence determines native success;
recording completeness is reported separately. See
[native integration](../../docs/robobridge.md) for preparation, agent interfaces
and evidence, and [task02](../task02/README.md) for task curation.

Protocol version: `0.10.4-robobridge`.
