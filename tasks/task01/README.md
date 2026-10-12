# Task 01: RoboCasa

Ten composite kitchen tasks use the Panda–Omron embodiment. The eight existing
tasks are retained; `PrepareVeggieDip` and `PrepareVegetableRoasting` add fridge,
appliance and sequential washing/placement requirements. See the
[catalog](catalog/README.md) for membership.

Each task runs one seed-0 episode with a task-specific budget of 1,200–7,200
steps at 20 Hz, stepped execution, native stop-on-success and an eight-hour
agent wall limit. Seven limits use the official registry; cheesecake filling,
veggie dip and vegetable roasting use fixed estimates based on related tasks.
See [native budgets](../../docs/task-budgets.md) for every limit and its source.

Reviewed instructions retain the native goals and clarify only ambiguous
completion conditions. The catalog is the authoritative goal. Seven tasks declare
dynamic object/burner fields in `protocol.instruction_bindings`; after environment
initialization, the owner fills them from `roboenv describe` public context before
the first model call. Native wording remains reference text and is never appended
to the goal. The manifest explicitly lists reviewed differences as overrides.
No numeric predicate thresholds, trajectories or grasp poses are supplied to agents.

```sh
make sim-robocasa
make task01
rlebench list task01
rlebench run task01 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

The [manifest](manifest.yaml) is the default protocol. Explicit `--config` files
belong under ignored `.local/`; regenerating tasks records their effective
protocol. Generated packages live under `generated/task01/`.
Docker must be able to read the generated directories and their simulator bind
mounts. Keep any evaluation snapshot with its preparation receipt.

Only owner evidence determines success. The verifier preserves the terminal
verdict, budget and journal; Harbor retains agent sessions and usage. RoboEnv
captures spectator MP4s, archived unchanged with its manifest and frame mapping
in `verifier/evidence.tar.gz`. `artifacts.json` records video/export failures
separately from native scores. Workspace snapshots retain public inputs and
agent resources. There is no RLE replay, re-rendering or video-editing stage.

See [architecture](../../docs/architecture.md) and
[agents and endpoints](../../docs/agents.md) for lifecycle and credentials.
