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
limit. All four suites use 600 agent action steps plus RoboEnv's five charged
initialization steps, giving a total runtime limit of 605 at 20 Hz. Public
action-step counts and limits exclude initialization; raw verifier evidence
retains it. Initialization itself remains unchanged. See
[native budgets](../../docs/task-budgets.md).

The verifier checks suite/task/state selectors, seed, controller, asset and
initial-state hashes, terminal budget, owner journal and native verdict. A valid
unsuccessful episode scores zero; invalid evidence is reported separately.

```sh
make sim-libero
make task02
rlebench list task02
rlebench run task02 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

Preparation generates Harbor packages under `generated/task02/`. Original owner
recordings and native evidence follow the shared
[retention contract](../../docs/architecture.md#evidence-and-storage).
