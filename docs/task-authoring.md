# Adding a task family

Create `tasks/taskNN/` with `__init__.py`, `manifest.yaml`, and `build.py`.
Keep its protocol and catalog there. Use `src/rlebench2/task_harness/` for
generation, coordinator, verifier, image hooks and templates; declare backend
differences in the shared runtime instead of copying a family-local harness.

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
`rlebench2.agent_adapters.image.prepare_agent` builds the common agent image.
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

Task 02 demonstrates explicit official fixed-state selection and finite or
unlimited native horizons. A new backend needs native lifecycle, image and
recording hooks before it can use the same preparation pipeline.

All five families use `rlebench2.task_harness` for common generation, image hooks and
private episode verification. Their family modules select a backend; authored
manifests carry episode budgets and instance IDs. Shared owner modules are
root-only in the agent image. New image hooks outside `tasks/taskNN/` must declare
`simulator_inputs` so changes invalidate the simulator build cache.

Family directories contain a manifest, authored catalog, small `build.py` hooks
and concise documentation. `task_harness/backends.py` declares metadata identity,
initialization selectors and native evidence format; native control remains in RoboEnv.
The shared coordinator and verifier preserve native identity, verdicts and the
versioned feedback/workspace policy. `environment.recording: true` additionally
enables RoboEnv spectator MP4 capture and preserves its manifest and videos. Avoid another family-local
copy of this lifecycle.
See [native budgets](task-budgets.md) for current values and their rationale.

Keep runtime code, authored task definitions, concise docs and tests protecting
lifecycle, native identity, scoring or privacy contracts in Git. Keep task review
and publication tools in ignored `tasks/taskNN/dev/`, selection research and
one-off configs in `.local/taskNN/`, and their tests in `.local/tests/`. Local
skills belong under ignored `.agents/`. Tracked tests must not depend on them.
