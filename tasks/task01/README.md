# Task 01: RoboCasa

Ten composite kitchen tasks use the Panda–Omron embodiment. The [catalog](catalog/)
and [manifest](manifest.yaml) define membership and the protocol: one seed-0
episode, 6,000 steps at 20 Hz, stepped execution, native stop-on-success and an
eight-hour agent wall limit. See [control budgets](../../docs/task-budgets.md).

Reviewed catalog goals clarify native completion conditions. Seven tasks bind
dynamic object/burner fields to initialized public `task.context`; the owner
resolves them before the first model call. Native text is retained as reference.
The manifest records reviewed overrides and public bindings.

```sh
make sim-robocasa
make task01
rlebench list task01
rlebench run task01 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

Generated packages live under `generated/task01/`. Keep the preparation receipt
with evaluation snapshots, and ensure Docker can access generated directories
and any declared mounts. See [architecture](../../docs/architecture.md) for
native evidence, recording and resource retention, and
[agents and endpoints](../../docs/agents.md) for credentials.
