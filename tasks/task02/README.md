# Task 02: LIBERO

All 40 tasks of the official Spatial, Object, Goal and Long suites are included
in native task order within each suite. LIBERO-90 is outside this collection.

| Catalog positions | Native suite | Task IDs |
|---|---|---|
| 01–10 | `libero_10` (Long) | `libero/libero-10-01` through `libero/libero-10-10` |
| 11–20 | `libero_spatial` | `libero/libero-spatial-01` through `libero/libero-spatial-10` |
| 21–30 | `libero_object` | `libero/libero-object-01` through `libero/libero-object-10` |
| 31–40 | `libero_goal` | `libero/libero-goal-01` through `libero/libero-goal-10` |

Each task uses its native Panda rig, including the floor rig for Object tasks.
Catalog goals include reviewed [BenchMend instructions](https://benchmend-gallery.static.hf.space/gallery/libero/index.html?version=revision)
and native-predicate clarifications, declared in `instruction_overrides`.
Native suite/task selectors and success predicates remain unchanged.

The [manifest](manifest.yaml) specifies one episode, seed 0, official initial-state
index 0, stepped execution, native stop-on-success, and an eight-hour agent wall
limit. All four suites use 600 control steps at 20 Hz; Kinex-Sim's five native
initialization intervals are outside the budget. See
[control budgets](../../docs/task-budgets.md).

The verifier checks the task, seed, initial state and initialization frames,
terminal budget, control period and native verdict. A valid unsuccessful episode
scores zero; invalid evidence is reported separately.

```sh
make sim-libero
make task02
kinex-eval list task02
kinex-eval run task02 -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

If needed, prepare assets once with `kinex-sim prepare libero --project ../kinex-sim`. Preparation generates Harbor
packages under `generated/task02/`. Owner recordings and native evidence follow the
shared [retention contract](../../docs/architecture.md#evidence-and-storage).
