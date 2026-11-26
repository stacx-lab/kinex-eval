# Task 04: RoboDojo

The catalog contains **42 tasks** from pinned RoboDojo
`task/RoboDojo/config/*.yml` and matching classes. The [manifest](manifest.yaml)
selects all catalog tasks.

Tasks use the ARX X5 basic rig with joint and gripper targets and native saved-layout resets. The single episode uses
seed 0 as the native saved-layout selector. Catalog instructions specify native
completion conditions. Four language tasks include categories, target descriptions
or colors from the initialized public context. Each agent receives the resolved
goal before its first model call; native text is retained as reference. The
[manifest](manifest.yaml) records instruction clarifications and dynamic fields.

All 42 tasks use 1,875 control steps at 25 Hz (`75 × control frequency`), stepped
execution, native stop-on-success and an eight-hour agent wall limit.
See [control budgets](../../docs/task-budgets.md).

The verifier checks the effective saved layout, task, seed, terminal budget,
control period and native verdict. Native
partial reward is retained separately from binary success. Missing assets,
layouts or unsupported native rig configurations are initialization errors, not
scored task failures.

Prepare assets first with `kinex-sim prepare robodojo`; the image accepts the Isaac
Sim EULA as kinex-sim's runtime does.

```sh
make sim-robodojo
make task04
kinex-eval list task04
kinex-eval run task04 -a kinex -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

Owner recordings and native evidence follow
the shared [retention contract](../../docs/architecture.md#evidence-and-storage).
