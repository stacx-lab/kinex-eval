# Notes for coding agents

Kinex-Eval evaluates [Kinex](https://github.com/stacx-lab/kinex) on the simulators of
[Kinex-Sim](https://github.com/stacx-lab/kinex-sim). Start with [README.md](README.md) and
[Execution and evidence](docs/architecture.md); each task family has its README under `tasks/`.

- **Three codebases:** Kinex is the only agent and Kinex-Sim the only simulator provider. Kinex-Eval owns
  protocols, Harbor generation, the Kinex adapter and workspaces, verification and reports; Kinex-Sim owns
  simulation, device profiles, step limits and native verdicts. Do not add other simulation runtimes or agent
  adapters.
- **Companions from source:** use the sibling Kinex and Kinex-Sim checkouts as they are, never a version pin:
  their build, CLI, Pi session and auth contracts and Kinex-Sim's embedding API on main
  ([Kinex with Kinex-Sim](docs/kinex-sim.md)). Check contracts, not versions; when a companion changes one,
  change the code that uses it.
- Keep Kinex-Eval independent of Kinex-Sim internals. Changes that preserve the public API should
  require no Eval changes. Pass configuration names through unchanged, let Kinex-Sim select defaults
  and resolve aliases, and use the exported profiles. Never maintain a local list of configuration
  names or branch on them. Test the [integration boundary](docs/kinex-sim.md#integration-boundary)
  with arbitrary names and public API responses.
- **Task families:** each family keeps its manifest, curated catalog, build entry point and README under
  `tasks/taskNN/`, and all of them share `src/kinex_eval/task_harness/` for configuration, generation, images,
  coordinator and verifier; declare backend differences there, without duplicating harnesses. A simulator
  without a Kinex-Sim integration has no family. Manifests define episode counts, seeds and instance
  selection; Kinex-Sim's catalog defines step limits.
- **Runtime extensions:** an installed adapter (`kinex_eval.extensions`) may add model devices and their images
  to a family's episodes; the protocol, seeds, step limits and grading stay Kinex-Sim's and this harness's.
- **Evidence:** every harness receives the same public environment facts. Never put owner observations,
  hidden seeds or verifier code in agent inputs; only owner evidence determines scores, and agent files are
  untrusted.
- **Repository contents:** commit the runtime, task definitions, concise documentation and the tests that
  protect their contracts. Generated tasks, deployments, credentials, experiment configs and results stay
  local; `.local/`, `generated/`, `jobs/` and `tasks/taskNN/dev/` are ignored, and tracked tests must not
  import from them.
- **Publication:** results go to the `kinex-benchmark` Space and `kinex-traces` dataset under the Hugging Face
  organization `stacx-lab`, only when requested, with the destination revisions recorded
  ([publication](docs/task-budgets.md#publication)).
- **Checks:** run `make test` and `make lint` with the sibling checkouts (see the README's Contributing).
  Simulator boot, GPU and model-backed runs are separate validation; report them apart from CPU tests.
- **Releases:** `VERSION` is the only place the version is written. Pushing tag `vX.Y.Z` that matches it runs
  [the release workflow](.github/workflows/release.yml), which tests against the pinned companions and
  publishes the GitHub release.
