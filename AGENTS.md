# RLE-Bench

`rlebench2` owns benchmark protocols, Harbor generation, agent workspaces,
verification, and reporting. RoboEnv owns simulation, device facts, and native
verdicts. Never import `roboenv.harbor` or its Kinex integration.

The Kinex companion is `stacx-lab/kinex`: Pi-powered standalone plus `@kinex/core`
and the native host adapters. Target its current build, CLI and Pi session/auth
contracts. `kinex-legacy` is historical and is not a supported runtime fallback.

Keep task-specific protocols, generators, templates and runtime utilities under
`tasks/taskNN/`. Shared CLI, I/O, workspace and agent adapters belong in
`src/rlebench2/`. Generated Harbor tasks,
deployments, credentials, and experiment output are local artifacts.

Commit only the benchmark runtime, task definitions, concise usage documentation,
and tests needed to protect those contracts. Keep campaign review/publication
tools, experiment plans, one-off configs, and their tests local and untracked.
Shared runtime utilities belong in `src/rlebench2/`, not duplicated task harnesses.

All harnesses receive the same public environment facts. Kinex gets a `.kinex`
projection; other agents receive Markdown references and the RoboEnv SDK/CLI.
Never include owner observations, hidden seeds, or verifier code in agent inputs.
Only owner evidence determines simulation scores; agent files are untrusted.

Run `make test` and `make lint`. GPU and paid-model runs are separate validation
steps; report them independently of CPU tests and task-format validation.
