# RLE-Bench

`rlebench2` owns benchmark protocols, Harbor generation, agent workspaces,
verification, and reporting. RoboEnv owns simulation, device facts, and native
verdicts. Never import `roboenv.harbor` or its Kinex integration.

The Kinex companion is `stacx-lab/kinex`: Pi-powered standalone plus `@kinex/core`
and the native host adapters. Target its current build, CLI and Pi session/auth
contracts. `kinex-legacy` is historical and is not a supported runtime fallback.

Keep each task's manifest, curated catalog, build entry point and README under
`tasks/taskNN/`. All families use `src/rlebench2/task_harness/` for shared
configuration, generation, images, coordinator and verifier; declare necessary
backend differences explicitly, without duplicating harnesses. Native control
and success remain in RoboEnv. Harbor agent adapters and their image support live
in `src/rlebench2/agent_adapters/`; Kinex-specific modules belong in its `kinex/`
subpackage. `family_loader.py` loads the family build hooks; shared CLI, I/O and
workspace setup live directly under `src/rlebench2/`. Generated Harbor tasks,
deployments, credentials, and experiment output are local artifacts.

Commit only the benchmark runtime, task definitions, concise usage documentation,
and tests needed to protect those contracts. Keep campaign review/publication
tools, experiment plans, one-off configs, and their tests local and untracked.
Shared runtime utilities belong in `src/rlebench2/`, not duplicated task harnesses.
Local skills live under ignored `.agents/`; review tools under `tasks/taskNN/dev/`;
one-off selection/configuration evidence and tool tests under `.local/`.
Tracked tests must not import ignored helpers. Preserve local tools and evidence.
Read each live manifest: episode counts, native limits and instance selection are
backend-specific; historical run settings are not current defaults.

Results using manifest version `0.10.3-native-steps` target the separate Hugging
Face Space **Kinex Benchmark (Native Control Budget)** and its dedicated paired
Dataset. Both are pending creation; create them only when the user requests it
for an actual run/publication, then record their exact repository IDs. Follow
[the destination policy](docs/native-budget-publication.md); keep these results
separate from existing benchmark publications and preserve historical budgets.

All harnesses receive the same public environment facts. Kinex gets a `.kinex`
projection; other agents receive Markdown references and the RoboEnv SDK/CLI.
Never include owner observations, hidden seeds, or verifier code in agent inputs.
Only owner evidence determines simulation scores; agent files are untrusted.

Run `make test` and `make lint`. GPU and paid-model runs are separate validation
steps; report them independently of CPU tests and task-format validation.
