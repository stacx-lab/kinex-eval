# Task 10: RoboDojo native control

All **42 RoboDojo tasks** use RoboBridge with task04's curated goals, ordering and
seed-0 saved layouts. Each task has one episode, an eight-hour agent wall limit
and **1,875 control steps**. Actions specify complete named joint/gripper targets
and advance over the native observation interval. EE actions are unsupported.

```sh
rlebench prepare-sim task10 --robobridge ../robobridge
rlebench prepare task10 --robobridge ../robobridge --kinex ../kinex
rlebench run task10 -a codex -m openai/MODEL --device cuda:0 --dry-run
```

Prepare the backend and required assets before building the simulator image.
Remove `--dry-run` to evaluate the prepared tasks. The [manifest](manifest.yaml)
and [catalog](catalog/) define the effective goals, seeds and budgets.

Agents receive native camera and proprioception observations, action descriptions
and calibration through the SDK/CLI. Owner evidence determines native success;
recording completeness is reported separately. See
[native integration](../../docs/robobridge.md) for preparation, agent interfaces
and evidence, and [task04](../task04/README.md) for task curation.

Protocol version: `0.10.4-robobridge`.
