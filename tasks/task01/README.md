# Task 01: RoboCasa

Ten composite kitchen tasks use rosbridge's Panda–Omron rig. The [catalog](catalog/)
and [manifest](manifest.yaml) define membership and the protocol: one seed-0
episode, 6,000 control steps at 20 Hz, stepped execution, stop on native success
and an eight-hour agent wall limit. See [control budgets](../../docs/task-budgets.md).

Catalog instructions specify native completion conditions. Seven tasks include
object or burner assignments from the initialized scene. The agent receives the
resolved goal before its first model call; native text is retained as reference.
The manifest records instruction clarifications and dynamic fields.

```sh
make sim-robocasa
make task01
rlebench list task01
rlebench run task01 -a kinex -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

Prepare assets first with `rosbridge prepare robocasa`. `scrub-cutting-board` uses
upstream's target split. The verifier checks the task, seed, budget, control period
and native verdict. See [Kinex with rosbridge](../../docs/rosbridge.md) for
preparation and evidence, and [agents and endpoints](../../docs/agents.md) for
credentials.
