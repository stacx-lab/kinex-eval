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

When the Kinex companion is built with `npm ci && npm run build` and Node is available, an offline integration
test runs the Python adapter through the real `kinex run` CLI, captures Pi JSONL
sessions, and checks fresh episodes, usage, model/effort/tier and over 100 tool turns.

Endpoint tests verify routing, credential references, and authentication
isolation. They do not certify access to a live vendor account. Container
installation, GPU kitchen execution, and paid-model performance must be reported
separately from CPU tests and task-format validation.
