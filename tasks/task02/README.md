# Task 02: LIBERO

All 40 tasks of the official Spatial, Object, Goal and Long suites are included.
The existing ten Long (`libero_10`) task definitions, IDs and directory positions
are unchanged. The other suites are appended in native task order (IDs 0–9).
LIBERO-90 is a separate suite and is outside this 40-task collection.

| Catalog positions | Native suite | Task IDs |
|---|---|---|
| 01–10 | `libero_10` (Long) | `libero/libero-10-01` through `libero/libero-10-10` |
| 11–20 | `libero_spatial` | `libero/libero-spatial-01` through `libero/libero-spatial-10` |
| 21–30 | `libero_object` | `libero/libero-object-01` through `libero/libero-object-10` |
| 31–40 | `libero_goal` | `libero/libero-goal-01` through `libero/libero-goal-10` |

Each task uses its native Panda rig, including the floor rig for Object tasks.
The 30 additions use the matching
[BenchMend revision](https://benchmend-gallery.static.hf.space/gallery/libero/index.html?version=revision)
where available (Spatial 05, Object 01/05, Goal 01/06/10), otherwise the
[Gallery original instruction](https://benchmend-gallery.static.hf.space/gallery/libero/index.html).
Plate and cream-cheese placements additionally clarify centering, as the native
`On` predicate checks contact and horizontal center proximity. All additions
are listed in `instruction_overrides` so their reviewed Gallery wording governs
completion even when it differs from the pinned BDDL language. Native suite,
task and initial-state selectors and success predicates are unchanged.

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

Preparation generates ignored Harbor packages under `generated/task02/`.
RoboEnv captures spectator MP4s during the episode; `verifier/evidence.tar.gz`
retains them with their native manifest and frame mapping. `artifacts.json`
reports recording status separately from the native score. There is no RLE
replay, offline render or video-editing stage. Container/GPU startup and measured
agent performance require their own validation.
