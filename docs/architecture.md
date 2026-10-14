# Architecture

Harbor schedules agents, enforces deadlines and collects logs. RoboEnv owns
simulation, device facts and native verdicts. RLE owns benchmark protocols,
workspace projection and reporting; it never imports `roboenv.harbor` or
RoboEnv's Kinex integration.

## Source layout

| Location | Responsibility |
|---|---|
| `cli.py`, `runner.py`, `report.py` | Commands, Harbor jobs and result summaries |
| `prepare.py`, `vendor.py`, `artifacts.py` | Build caching, source staging and owned-output cleanup |
| `family_loader.py`, `tasks/taskNN/build.py` | Task-family discovery and backend hooks |
| `task_harness/` | Configuration, generation, images, coordinator and verifier |
| `task_harness/backends.py` | Backend identity, initialization selectors and evidence formats |
| `agent_adapters/` | Harbor adapters, request policy and shared agent image |
| `agent_adapters/kinex/` | Kinex authentication, workspace projection, launcher and trace export |
| `workspace.py`, `recording.py`, `usage.py` | Public workspace setup, retained resources and usage accounting |
| `tasks/taskNN/` | Manifest, curated catalog, build hook and family README |

The package is `rlebench2` and the CLI is `rlebench`. Family hooks share one
runtime; simulator control and success predicates stay in RoboEnv.

## Images and lifecycle

`prepare-sim` builds a self-contained simulator and exports its catalog.
`prepare` reuses it, builds the task owner and agent images, then generates Harbor
tasks under `generated/taskNN/`. Content hashes identify build inputs. The runner
discovers generated `task.toml` files directly.

The wheel carries coordinator, verifier and templates. Deployment receipts must
match `RUNTIME_SCHEMA` in `task_harness/__init__.py` (currently
`rlebench/task-harness/6`). Re-prepare task/agent images after runtime changes;
regenerating tasks alone cannot update installed modules. Historical packages
retain their matching source and images.

Each task has two Compose services: `main` runs the agent as UID 1000; `sim`
runs the owner coordinator. The shared volume separates public device exports
from root-only owner state. Only the root verifier can access the owner socket
and retained evidence. Agent files cannot determine scores.

RoboEnv `launch` receives the task YAML, catalog, native interpreter and runtime
paths. The owner controls seeds, initialization, `max_steps` and
`stop_on_success`. `status` exposes lifecycle and budget; `stop` finalizes the
world and returns its native judgment. The worker is released while the
supervisor retains idempotent stop/status responses until close. Clients cannot
reset or restore the world. Each episode starts a fresh service and conversation.

## Public workspaces

RoboEnv's `export_documentation` provides live device facts, schemas and
connections. Common setup supplies `instruction.md`, a self-contained
`harness.md`, and `tools/`, `skills/` and `memos/` directories.

The Kinex adapter projects the same public facts into `.kinex/workspace.yaml`,
`.kinex/devices/`, `.kinex/tools/`, `.kinex/skills/` and `.kinex/memos/`. Its hook
runs before each episode, after Harbor uploads step files. Connections refresh;
learned resources persist. Common setup does not select an agent. Owner
observations, hidden seeds and verifier code never enter either workspace.

## Evidence and storage

The verifier checks private terminal records, initialization identity and the
owner action journal. Reports keep native success, evidence validity and agent
execution status separate. Provider errors do not establish a physical cause.

Owner recording uses RoboEnv's default 10 simulation FPS and camera views.
RLE archives original MP4s, `manifest.json`, `frames.jsonl` and diagnostics under
`episode/evidence/recording/` in `verifier/evidence.tar.gz`. Finalized video is
not proof of lossless capture; native frame/drop counters remain authoritative.
Native results are saved before export. Export has a separate five-minute limit,
retains partial archives and records failures in `verifier/artifacts.json`.
Agent sessions, usage and resource snapshots are retained separately.

Companion sources and assets persist in `third_party/`; simulator outputs live
in `.local/simulators/`, task builds in `.local/prepared/`, and evidence in `jobs/`.
Ownership records restrict cleanup to generated outputs and labeled images.

## Validation

Run `make test` and `make lint`. Set `ROBOENV_PROJECT` and
`RLEBENCH_TEST_KINEX` to the selected companion paths to exercise native catalogs,
real RoboEnv CPU services and built Kinex/Pi sessions with an offline provider.
Native sources and built Kinex must be available; missing prerequisites cause
explicit skips. Set `RLEBENCH_TEST_CODEX` for the optional native Codex binary
checks. A writable `TMPDIR` may be selected for temporary test files.

The suite covers all 164 catalog definitions, selection and budget propagation,
resolved prompts, initialization/verdict evidence, recording, provider usage,
authentication, build caching and cleanup. Docker builds are mocked. Offline
Kinex tests cover fresh sessions, tools, model settings and request recovery.
Distribution tests build both archives and check required files and local-tool
exclusions. These checks do not certify live vendor access or GPU task success.

`make dist` builds the source archive and then a wheel from that archive.
Source releases include all nine task families, docs, Makefile and tests;
runtime wheels carry only the Python package and required templates/launcher.

## Native interfaces

Task08–10 select RoboBridge through the shared provider boundary. They follow the
same preparation, coordinator, root verifier, workspace and reporting lifecycle.
Native observation/action documentation replaces device exports; owner evidence
uses RoboBridge’s sealed MessagePack journal. Simulator receipts, images and caches
are provider-specific. See [native integration](robobridge.md).
