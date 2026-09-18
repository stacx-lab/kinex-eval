# RLE-Bench

`rlebench2` owns benchmark protocols, Harbor generation, agent workspaces,
verification, and reporting. RoboEnv owns simulation, device facts, and native
verdicts. Never import `roboenv.harbor` or its Kinex integration.

Keep task-specific protocols, generators, templates and runtime utilities under
`tasks/taskNN/`. Shared CLI, I/O, workspace and agent adapters belong in
`src/rlebench2/`. Generated Harbor tasks,
deployments, credentials, and experiment output are local artifacts.

All harnesses receive the same public environment facts. Kinex gets a `.kinex`
projection; other agents receive Markdown references and the RoboEnv SDK/CLI.
Never include owner observations, hidden seeds, or verifier code in agent inputs.
Only owner evidence determines simulation scores; agent files are untrusted.

Run `make test` and `make lint`. GPU and paid-model runs are separate validation
steps; report them independently of CPU tests and task-format validation.
