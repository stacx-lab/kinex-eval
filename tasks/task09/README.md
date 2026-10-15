# Task 09: RoboTwin native control

All **50 RoboTwin tasks** use RoboBridge with task03's curated goals and ordering.
Each task has one episode and an eight-hour agent wall limit. Budgets are
**400–1,700 control steps**: each absolute joint/gripper target advances one
25 Hz interval (10 physics ticks) without trajectory planning. EE actions are
unsupported.

The [manifest](manifest.yaml) uses seed 0 with 18 overrides. Three tasks have
different seeds from task03; see [evaluation seeds](../../docs/task-seeds.md).

```sh
rlebench prepare-sim task09 --robobridge ../robobridge
rlebench prepare task09 --robobridge ../robobridge --kinex ../kinex
rlebench run task09 -a codex -m openai/MODEL --device cuda:0 --dry-run
```

Prepare the backend and required assets before building the simulator image.
Remove `--dry-run` to evaluate the prepared tasks. The [manifest](manifest.yaml)
and [catalog](catalog/) define the effective goals, seeds and budgets.

Agents receive native camera and proprioception observations, action descriptions
and calibration through the SDK/CLI. Owner evidence determines native success;
recording completeness is reported separately. See
[native integration](../../docs/robobridge.md) for preparation, agent interfaces
and evidence, and [task03](../task03/README.md) for task curation.

Protocol version: `0.10.4-robobridge`.
