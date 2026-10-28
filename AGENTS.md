# RLE-Bench

`rlebench2` owns benchmark protocols, Harbor generation, agent workspaces,
verification, and reporting. The selected environment provider owns simulation,
public interface facts, and native verdicts. Never import `roboenv.harbor` or its
Kinex integration.

The Kinex companion is `stacx-lab/kinex`: Pi-powered standalone plus `@kinex/core`
and the native host adapters. Target its current build, CLI and Pi session/auth
contracts. `kinex-legacy` is historical and is not a supported runtime fallback.

Keep each task's manifest, curated catalog, build entry point and README under
`tasks/taskNN/`. All families use `src/rlebench2/task_harness/` for shared
configuration, generation, images, coordinator and verifier; declare necessary
backend differences explicitly, without duplicating harnesses. Native control
and success remain in the selected provider: RoboEnv for task01–06, RoboBridge
for task08–10; rosbridge is an optional provider for task02–04. Task11 uses
RoboEnv's Isaac Lab T2 devices. Task12 uses rosbridge's pinned RoboTwin 2.0-Plus suites. Native families expose unmodified policy payloads and no device
abstraction. Harbor agent adapters and their image support live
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
Dataset, both at `RLE-Bench/kinex-benchmark-native-control-budget`. Publish only
when requested and record the exact destination revisions. Follow
[the destination policy](docs/task-budgets.md#publication); keep these results
separate from existing benchmark publications and preserve historical budgets.

Within each provider, harnesses receive the same public environment facts.
RoboEnv supplies a `.kinex` device projection for Kinex and Markdown references
with its SDK/CLI for other agents. RoboBridge supplies native interface references
and its SDK/CLI without device profiles.
rosbridge exports ROS device profiles; its runtime extensions keep research
execution in the external adapter package and native grading in the provider.
Never include owner observations, hidden seeds, or verifier code in agent inputs.
Only owner evidence determines simulation scores; agent files are untrusted.

Run `make test` and `make lint`. GPU and paid-model runs are separate validation
steps; report them independently of CPU tests and task-format validation.
