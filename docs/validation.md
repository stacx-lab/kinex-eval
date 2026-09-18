# Validation

Run after code changes:

```sh
make test
make lint
```

CPU tests cover catalog selection, Harbor task generation, workspace projections,
owner evidence, cleanup, image-build sequencing, endpoint resolution, and run
configuration. External builds are mocked; lifecycle tests use a real RoboEnv
CPU worker. No paid model or GPU is required.

When the Kinex companion and Bun dependencies are installed, an offline integration
test also runs the Python adapter through the real `kinex run` and `kinex export` CLI.

For Docker/Harbor integration, run the [Task 01 smoke checks](../tasks/task01/README.md#cpu-acceptance).
They use a toy world; the Kinex check uses its scripted provider. Run Kinex's
`bun test` and `bun run typecheck` when changing its native provider code.

Endpoint tests verify routing, credential references, and authentication
isolation. They do not certify access to a live vendor account. Container
installation, GPU kitchen execution, and paid-model performance must be reported
separately from CPU tests and task-format validation.

Earlier local acceptance evidence remains under `.local/`, `jobs/`, and
`third_party/validation/`. Historical container results predate the current
CLI and must not be treated as validation of new changes.
