---
name: add-rlebench-task
description: Add an RLE-Bench-inhouse task family from a specified simulator and native subtasks, including protocol, private verification, generation, documentation, and offline validation. Use for benchmark task integration; evaluation and publication are separate actions.
---

# Add an RLE-Bench task

Work from the benchmark checkout. Read `AGENTS.md`, `docs/task-authoring.md`, and
the selected simulator's existing family. Inspect dirty changes before editing.
The authored family owns its catalog, protocol, simulator recipe, templates and
harness. RoboEnv owns native lifecycle, devices, asset preparation and success.
Do not import RoboEnv's Harbor or Kinex integration.

## Existing simulator recipes

For RoboCasa use task01; for LIBERO use task02. Native IDs must come from a
prepared/discovered RoboEnv catalog, not inferred English names. Long is
`suite_name: libero_10` with zero-based native IDs. Preserve the native task's
scene-specific robot and instruction. CLI family discovery is automatic.

Run the bundled helper using the repository interpreter:

```sh
.venv/bin/python .agents/skills/add-rlebench-task/scripts/add_task.py task03 \
  --simulator libero --subtasks libero/10_3 libero/10_8 \
  --roboenv third_party/RoboEnv
```

Alternatively pass `--source PATH_TO_DISCOVERED_TASKS`; use `--config PATH` for an
explicit protocol. The helper creates a complete authored directory atomically,
refuses existing destinations, and copies no historical controllers/results.
It performs metadata discovery only; it does not download assets, build images,
launch containers, call models, or publish results. Its supported recipes are
RoboCasa and LIBERO. Missing assets require explicit simulator preparation.

## Protocol and evidence

Follow the recipe episode count (task01: five; task02: three), with fresh
worlds/conversations and learned resources retained within a subtask unless the
request specifies otherwise. No transfer across subtasks.
Use native binary success, root-owned evidence, private seeds/initial states,
one attempt per episode, and zero infrastructure retries. Invalid evidence must
halt the sequence and remain distinct from a valid native failure.

Budget values belong to the simulator recipe: task01 and task02 currently use
5,000 native intervals and an 8-hour safety timeout. The LIBERO implementation
also supports explicit unlimited horizons when requested.
Native steps, model loops, and wall time are different counters. LIBERO seeds do
not select official fixed states: assign `initial_state_indices` explicitly and
validate their identity against owner initialization evidence. Do not compare
this joint-device protocol to official OSC scores or treat learning episodes as
independent zero-shot replicates. Keep selection evidence out of agent inputs.

If a new simulator has no recipe, implement and validate the family hooks before
registering it in the helper's `RECIPES`. Audit native termination/freezing,
recording, exported robot facts, dependencies/assets and private verifier
semantics. Do not substitute backend names into another simulator's Dockerfile
and call the integration complete.

## Validation and completion

- List the family and generate all steps with the real Harbor loader using
  temporary exports/deployment fixtures. Check every robot binding, episode
  budget/initial state, identical public facts across harnesses, and private data
  separation. Fixtures are not deployable image evidence.
- Exercise owner lifecycle, native success versus termination, unlimited/finite
  budgets where supported, tampered initialization and incomplete journals.
- Run `make test` and `make lint`; run changed RoboEnv contract checks separately.
  Do not start model evaluation unless requested. Simulator image builds and GPU
  smoke checks are separate validation with separate claims.
- Add the family README and any useful Make target. Report changes, exact tests,
  inherited protocol choices, and runtime checks not performed. For future
  publication retain full private recordings and curate a separate lightweight
  tree excluding raw state/model binaries; do not publish automatically.
