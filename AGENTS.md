# kinex-eval

`kinex_eval` owns benchmark protocols, Harbor generation, agent workspaces,
verification, and reporting. kinex-sim owns simulation, public interface facts,
and native verdicts. Do not reintroduce RoboEnv or RoboBridge dependencies.

The Kinex companion is `stacx-lab/kinex`: Pi-powered standalone plus `@kinex/core`
and the native host adapters. Target its current build, CLI and Pi session/auth
contracts. `kinex-legacy` is historical and is not a supported runtime fallback.

Keep each task's manifest, curated catalog, build entry point and README under
`tasks/taskNN/`. All families use `src/kinex_eval/task_harness/` for shared
configuration, generation, images, coordinator and verifier; declare necessary
backend differences explicitly, without duplicating harnesses. Native control
and success remain in kinex-sim for task01–06; a simulator without a kinex-sim
integration has no family here. Harbor agent adapters and their image support live
in `src/kinex_eval/agent_adapters/`; Kinex-specific modules belong in its `kinex/`
subpackage. `family_loader.py` loads the family build hooks; shared CLI, I/O and
workspace setup live directly under `src/kinex_eval/`. Generated Harbor tasks,
deployments, credentials, and experiment output are local artifacts.

Commit only the benchmark runtime, task definitions, concise usage documentation,
and tests needed to protect those contracts. Keep campaign review/publication
tools, experiment plans, one-off configs, and their tests local and untracked.
Shared runtime utilities belong in `src/kinex_eval/`, not duplicated task harnesses.
Local skills live under ignored `.agents/`; review tools under `tasks/taskNN/dev/`;
one-off selection/configuration evidence and tool tests under `.local/`.
Tracked tests must not import ignored helpers. Preserve local tools and evidence.
Read each live manifest: episode counts, native limits and instance selection are
backend-specific; historical run settings are not current defaults.

Publish new benchmark Spaces, datasets and result updates under the Hugging Face
organization `stacx-lab`. RoboDojo and RoboCasa have separate Spaces and share
one dataset. Publish only when requested and record the destination revisions.
See [publication destinations](docs/task-budgets.md#publication) for the live
repositories and historical protocol archives.

All harnesses receive the same public environment facts. kinex-sim exports ROS
device profiles and retains native grading. Its runtime must provide the embedding
API documented in docs/kinex-sim.md.
Never include owner observations, hidden seeds, or verifier code in agent inputs.
Only owner evidence determines simulation scores; agent files are untrusted.

Run `make test` and `make lint`. GPU and paid-model runs are separate validation
steps; report them independently of CPU tests and task-format validation.
