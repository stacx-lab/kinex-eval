# Task 01: RoboCasa

Ten composite kitchen tasks use the Panda–Omron embodiment. The [catalog](catalog/)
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
rlebench run task01 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

Generated packages live under `generated/task01/`. Keep the preparation receipt
with evaluation snapshots, and ensure Docker can access generated directories
and any declared mounts. See [execution and evidence](../../docs/architecture.md) for
native evidence, recording and resource retention, and
[agents and endpoints](../../docs/agents.md) for credentials.
