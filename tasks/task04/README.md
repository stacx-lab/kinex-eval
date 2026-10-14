# Task 04: RoboDojo

The catalog contains **42 tasks** from pinned RoboDojo
`task/RoboDojo/config/*.yml` and matching classes. The [manifest](manifest.yaml)
selects all catalog tasks.

Tasks use the ARX X5 rig and native saved-layout resets. The single episode uses
seed 0 as the native saved-layout selector. The reviewed tasks listed
in `protocol.instruction_overrides` use reviewed instructions that clarify the
native completion conditions. Every task uses its catalog instruction as the
authoritative goal. Four language tasks declare dynamic fields for categories,
target descriptions, or colors. Before the first model call, the owner fills
these fields from the initialized public `task.context`. `roboenv describe`
also exposes native text as reference; it never extends or replaces the catalog
goal. All other tasks keep their catalog text unchanged. Instruction changes do not alter native predicates, task
identities, layouts, or budgets.

All 42 tasks use 1,875 action frames at 25 Hz (`75 × control frequency`), stepped
execution, native stop-on-success and an eight-hour agent wall limit. This
benchmark override reaches both the RoboEnv owner and native EvalEnv counters.
See [control budgets](../../docs/task-budgets.md).

The verifier checks the effective saved layout, task and embodiment configuration,
initial-state hash, owner journal, terminal budget and native verdict. Native
partial reward is retained separately from binary success. Missing assets,
layouts or unsupported native rig configurations are initialization errors, not
scored task failures. Catalog coverage does not certify every task's GPU initialization or solvability.

With existing Isaac license acceptance (`OMNI_KIT_ACCEPT_EULA=YES`):

```sh
make sim-robodojo
make task04
rlebench list task04
rlebench run task04 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

Image preparation verifies RoboEnv's public ARX asset closure; YAM conversion is
outside this embodiment. Original owner recordings and native evidence follow
the shared [retention contract](../../docs/architecture.md#evidence-and-storage).
