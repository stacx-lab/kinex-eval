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
test runs the Python adapter through the real Kinex application and Pi headless runner, captures Pi JSONL
sessions, and checks fresh episodes, usage, model/effort/tier and over 100 tool turns.

Endpoint tests verify routing, credential references, and authentication
isolation. They do not certify access to a live vendor account. Container
installation, GPU kitchen execution, and paid-model performance must be reported
separately from CPU tests and task-format validation.

Set `ROBOENV_PROJECT` and `RLEBENCH_TEST_KINEX` to the selected companion
checkouts to run source-catalog, real CPU-service and offline-provider checks.
The catalog checks compare native metadata and instructions, allowing only the
instruction overrides listed in each manifest. They require all 54 RoboDojo tasks,
all 40 LIBERO Spatial/Object/Goal/Long tasks, all 50 Aloha-AgileX RoboTwin tasks,
and the selections declared by the other families.
Budget checks require complete per-task manifest/catalog agreement, preserve
LIBERO's agent allowance after initialization, and compare RoboDojo/RoboTwin
limits against the 75-second control-frequency formula and pinned upstream
definitions, respectively. RoboCasa and SIMPLE checks require 300 × 20 Hz and
75 × 50 Hz. Generation checks
verify effective limits in owner, verifier, episode and agent inputs. Owner
instruction checks reject task-name placeholders and unresolved scene fields,
preserve catalog goals, and resolve public context fields before model dispatch.
Native episode text remains reference metadata. Offline adapter checks verify
that concrete catalog instructions reach the actual
Kinex session and provider request.
Missing native source checkouts or an unbuilt Kinex cause explicit integration
skips; they must not be reported as validated boundaries.

The default selection totals 154 tasks: 42 ordinary RoboDojo tasks, with all
12 random variants excluded, and no BEHAVIOR or RoboBallet tasks. Catalog checks
still cover all 177 definitions. Paused-family checks verify that empty selections
remain empty and fail before build effects, while explicit task IDs opt back in.
