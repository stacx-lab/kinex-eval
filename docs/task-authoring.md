# Adding a task family

Create `tasks/taskNN/` with `__init__.py`, `manifest.yaml`, and `build.py`.
Keep its protocol, catalog, templates, coordinator, verifier, and development
helpers there. Shared agent/workspace code belongs in `src/rlebench2/`.

The family module exposes:

| Hook | Purpose |
|---|---|
| `configuration(path=None)` | Load and validate the protocol |
| `task_source()` | Return the authored task catalog |
| `validate_tasks(available)` | Check native availability |
| `prepare_tasks(directory, available=...)` | Snapshot curated task YAMLs |
| `prepare_simulator(...)` | Build a self-contained native image; export `deployment`, `source`, `catalog` |
| `prepare_task_image(...)` | Layer the owner coordinator and SDK over that image |
| `generate(...)` | Render and validate numbered Harbor task directories |

All image hooks accept `tag` and `labels` for ownership-aware cleanup.
`rlebench2.agents.install.prepare_agent` builds the common agent image.
Simulator preparation is explicit; task preparation must never trigger it.
RoboEnv owns native source/asset acquisition and verification.

Generate each step's `instruction.md` from the task template and shared access
guidance; copy it into the workspace. Set `metadata.task_id` in `task.toml`.
The runner reads these files directly, without a generated task index.
Use Harbor's loader to validate every generated task.
Shared preparation publishes these packages under `generated/taskNN/`, which is
ignored by Git; keep authored files under `tasks/taskNN/`.

Publish public facts through RoboEnv's `export_documentation`. Common workspace
setup uses `harness.md`; the Kinex adapter alone provides its native projection.
Never put hidden seeds, owner observations, or verifier code in agent inputs.
Keep task goals and budgets in `instruction.md`, detailed device facts in the
public reference, and scoring in the private verifier.

Provide CPU lifecycle and verifier tests, then separate container and native
validation. A toy oracle validates the protocol, not robotics task solvability.
See [Task 01](../tasks/task01/README.md) as the working example.

## Repository skill and deterministic scaffold

Use [add-rlebench-task](../.agents/skills/add-rlebench-task/SKILL.md) with a simulator
and ordered native task IDs. Its helper supports the existing RoboCasa (task01)
and LIBERO (task02) recipes, creates an authored family atomically, and refuses
to replace a family. It never downloads assets or launches evaluation. Family
listing, preparation, generation, running and cleanup already discover taskNN
modules; a new CLI registry entry is unnecessary. Add a Make shortcut if useful.

[Task 02](../tasks/task02/README.md) demonstrates explicit official fixed-state
selection and unlimited native horizons. Copying task01's finite-budget verifier
without adapting these semantics is insufficient. A backend absent from the
helper's recipe map needs native lifecycle/image/recording hooks and tests before
it becomes an automatic recipe.
