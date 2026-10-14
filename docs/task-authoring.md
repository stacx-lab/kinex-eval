# Adding a task family

Create `tasks/taskNN/` with `__init__.py`, `manifest.yaml`, `build.py`, a curated
`catalog/` and a concise README. Use the shared `rlebench2.task_harness` runtime;
The selected provider owns simulator control, native success and asset acquisition.
RoboEnv is the default; task08–10 use `provider: robobridge` with the same hooks.
See [native integration](robobridge.md) for native payloads and owner evidence.

## Family hooks

| Hook | Purpose |
|---|---|
| `configuration(path=None)` | Load and validate the protocol |
| `task_source()` | Return the authored catalog |
| `validate_tasks(available)` | Check native availability and reviewed overrides |
| `prepare_tasks(directory, available=...)` | Snapshot curated task YAMLs |
| `prepare_simulator(...)` | Build the simulator; export deployment, source and catalog |
| `prepare_task_image(...)` | Layer the owner runtime and SDK over the simulator |
| `generate(...)` | Render Harbor packages |
| `validate_task(directory)` | Validate a generated task with Harbor's loader |

Image hooks accept `tag` and `labels` for ownership-aware cleanup. Declare shared
simulator build inputs in `simulator_inputs` so changes invalidate the cache.
Task preparation must not build the simulator implicitly. The common agent image
is owned by `agent_adapters/image.py`.

Declare backend metadata, initialization selectors and evidence formats in
`task_harness/backends.py`; reuse the coordinator and verifier. Generated packages
live under ignored `generated/taskNN/`, with stable `metadata.task_id` values.
The runner discovers `task.toml` files without a separate index.

## Protocol and instructions

`selection: all` selects the catalog; a task ID list selects a subset. An empty
list pauses the family: preparation/generation fails before build effects.
Explicit `--ids` or an alternate `--config` can opt retained tasks back in.
Manifests define episodes, seeds, initialization selectors, recording and native
step limits. See [control budgets](task-budgets.md) for units and current values.

The catalog's `task.yaml.instruction` is the sole task goal.
`protocol.instruction_overrides` declares reviewed differences from native source
metadata; it does not choose another runtime goal. Declare each `{field}` in
`protocol.instruction_bindings` as a path into the public `task.context` returned
by `environment.describe`. Validation rejects missing or extra fields.

After reset, the coordinator fills these fields from the initialized public
context. Static goals retain their text exactly. Before the agent becomes ready,
`instruction.json` records the resolved goal, bindings, prompt and native
reference in public state and private evidence. Every supported adapter delivers
the same resolved prompt before its first model call. Native reference text never
replaces or extends the catalog goal.

Put goals and budgets in `instruction.md` and device facts in RoboEnv's public
export. Keep hidden seeds, owner observations and scoring code private. The
Kinex adapter alone converts public resources to its native workspace format.
See [architecture](architecture.md) for image schemas and episode lifecycle.

## Checks and repository scope

Use [Task 01](../tasks/task01/README.md) as a build example and
[Task 02](../tasks/task02/README.md) for fixed-state selection. Add coverage to the
existing catalog, generation and verifier tests for new native contracts. A toy
CPU oracle proves lifecycle behavior, not robotics solvability. Run `make test`
and `make lint`; assess container/GPU startup separately.

Keep runtime, task definitions, usage docs and contract tests in Git. Keep review
and publication tools in ignored `tasks/taskNN/dev/`, local skills in `.agents/`,
and experiment configs/evidence in `.local/`. Tracked tests must not import those
helpers. Source distributions include task manifests, catalogs and build hooks;
verify new family assets are covered by `MANIFEST.in` and `make dist`.
