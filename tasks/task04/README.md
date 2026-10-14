# Task 04: RoboDojo

The catalog contains **42 tasks** from pinned RoboDojo
`task/RoboDojo/config/*.yml` and matching classes. The [manifest](manifest.yaml)
selects all catalog tasks.

Tasks use the ARX X5 rig and native saved-layout resets. The single episode uses
seed 0 as the native saved-layout selector. Catalog instructions specify native
completion conditions. Four language tasks include categories, target descriptions
or colors from the initialized public context. Each agent receives the resolved
goal before its first model call. Native text is available as reference through
`roboenv describe`. The [manifest](manifest.yaml) records instruction
clarifications and dynamic fields.

All 42 tasks use 1,875 control steps at 25 Hz (`75 × control frequency`), stepped
execution, native stop-on-success and an eight-hour agent wall limit. This
benchmark budget applies to both RoboEnv and the native evaluator.
See [control budgets](../../docs/task-budgets.md).

The verifier checks the effective saved layout, task and embodiment configuration,
initial-state hash, owner journal, terminal budget and native verdict. Native
partial reward is retained separately from binary success. Missing assets,
layouts or unsupported native rig configurations are initialization errors, not
scored task failures.

With existing Isaac license acceptance (`OMNI_KIT_ACCEPT_EULA=YES`):

```sh
make sim-robodojo
make task04
rlebench list task04
rlebench run task04 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

Image preparation checks the required ARX X5 assets. Original owner recordings and native evidence follow
the shared [retention contract](../../docs/architecture.md#evidence-and-storage).
