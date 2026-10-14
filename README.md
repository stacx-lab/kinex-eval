# RLE-Bench

Robotics tasks for coding agents, run through Harbor. RoboEnv owns simulation
and native verdicts; `rlebench2` owns task protocols, workspaces, and reporting.

Benchmark version **`0.10.3-native-steps`** supports the current Kinex and RoboEnv
companions: **154 selected tasks**, one episode each, seed **0**, and an eight-hour
agent wall limit. All **177 catalog entries** have explicit control budgets;
the default selection excludes 12 RoboDojo random variants and temporarily
pauses BEHAVIOR and RoboBallet (`selection: []`). All definitions remain available.
Reviewed instructions are shared with the standard checkout; native predicates
remain unchanged. See
[native control budgets](docs/task-budgets.md) for source revisions, all limits,
the RoboTwin accounting and fixed control-time overrides.

| Family | Selected tasks | Control steps |
|---|---:|---:|
| task01 / RoboCasa | 10 | 6,000 (300 × 20 Hz) |
| task02 / LIBERO Spatial, Object, Goal and Long | 40 | 605: 600 agent steps + five initialization steps |
| task03 / RoboTwin full suite | 50 | 400–1,700, using the official per-task integers |
| task04 / RoboDojo ordinary tasks | 42 | 1,875 (75 × 25 Hz) |
| task05 / BEHAVIOR (paused) | 0 | 5,867–39,090 |
| [task06 / SIMPLE G1](tasks/task06/README.md) | 12 | 3,750 (75 × 50 Hz) |
| [task07 / RoboBallet eight-arm reaching](tasks/task07/README.md) (paused) | 0 | 420 |

Results target the **Kinex Benchmark (Native Control Budget)**
[Space](https://huggingface.co/spaces/RLE-Bench/kinex-benchmark-native-control-budget)
and its [paired Dataset](https://huggingface.co/datasets/RLE-Bench/kinex-benchmark-native-control-budget). See the
[publication destination policy](docs/native-budget-publication.md).

## Setup

Requires Linux, Python 3.12, uv, Docker Compose, and NVIDIA Container Toolkit
for RoboCasa and LIBERO. Companion sources default to `../RoboEnv` and
`../kinex`; populated `third_party/` copies or symlinks are reused.

```sh
make install
source .venv/bin/activate
rlebench doctor --docker
make sim-robocasa  # Build simulator and assets explicitly.
make task01       # Build task/agent images and generate Harbor tasks.
```

Rebuild the simulator after native runtime, dependency, or asset changes.
Task, SDK, and agent changes only need `make task01`. To regenerate task files
using existing images: `make task01-assets`.

## Run

The run interface follows `../RLE-Bench`: `-a` selects the agent, `-m` the model,
and `-e` its endpoint and credentials. Export the corresponding API key first.

```sh
rlebench list task01
rlebench run task01 -a cc -m anthropic/MODEL --device cuda:0
rlebench run task01 -a codex -m openai/MODEL -e openai/api --device cuda:0
rlebench run task01 -a kinex -m openai/MODEL --device cuda:0
rlebench run task02 -a kinex -m openai/MODEL --reasoning-effort low --service-tier default
rlebench run task01/01-load-condiments-in-fridge -a cc -m kimi/MODEL -e kimi/kimi-code
rlebench run task01 -a agy -m google/MODEL --device cuda:0 cuda:1 -o jobs
rlebench summarize jobs
```

Targets can be family names, individual tasks, prepared directories, or paths
containing Harbor tasks. Multiple targets are accepted; overlapping tasks run
once. GPU pools run one task at a time per device. `--jobs N` controls CPU
concurrency for CPU-compatible tasks; RoboCasa needs a GPU. The default device
is `cuda:0`; `--gpu N` remains an alias.

Use `--dry-run` to inspect configuration without launching containers or models.
`--name NAME` names the job. Extra Harbor options follow `--`, for example
`-- --ak version=VERSION`. Use `--reasoning-effort` and `--service-tier` for
per-run model settings. Episodes always start with fresh conversations.
See [agents and endpoints](docs/agents.md) for credentials and custom servers.

## Prepare and clean

`prepare --ids ID ...` selects a subset; `--config PATH` overrides the family
protocol. `--out PATH` selects an empty preparation directory.

Keep per-run manifests, agent configs, variant labels, and campaign matrices
under ignored `.local/`; they are not runtime defaults. Copy a family manifest
there and set `selection`, `protocol.episodes`, and `protocol.seeds` for the run.
LIBERO also requires matching `initial_state_indices`. Pass that file to `prepare` or `generate` with `--config`.
Changing these inputs requires regenerating tasks before launch.

```sh
make task01-clean ARGS=--dry-run
make task01-clean       # Remove generated tasks and task/agent images.
make sim-robocasa-clean # Separately remove the simulator base.
```

Cleanup preserves companion sources, downloaded assets, and job evidence.
It removes only owned outputs and never forces deletion of images in use.

## Episode recording

All family manifests enable RoboEnv spectator recording. The owner captures
and encodes MP4s during execution using its default 10 simulation FPS and views.
Set `environment.recording: false` in an explicit config to disable it. RLE passes
`recording={}` to RoboEnv and archives its original videos, `manifest.json`,
`frames.jsonl` and encoder diagnostics in `verifier/evidence.tar.gz` under
`episode/evidence/recording/`. No replay, re-rendering or editing step is required.

The manifest retains RoboEnv's status, frame counts and dropped-sample counts;
finalized video is not a lossless trajectory or replay certificate. Native
results are saved before artifact export. `verifier/artifacts.json` reports
recording availability and archive failures separately from native scores.
Artifact export has a separate five-minute limit and retains partial archives.
Agent sessions, provider usage and workspace snapshots remain available.

## Version compatibility

Use the v0.10 companion checkouts for both local installation and prepared images.
Task YAMLs follow RoboEnv's canonical schema: lowercase task IDs, top-level
`stop_on_success`, and backend selectors in `backend_kwargs`. Native catalog
instructions must match discovery exactly; live `task.instruction` supplies
scene-dependent assignments. Old generated tasks need regeneration.

The v0.10 RoboEnv checkout must include the
[explicit RoboDojo frame-budget fix](https://github.com/stacx-lab/RoboEnv/commit/570581f3df63dd32b5ee295a7a25bda989bdb09a)
so the requested `max_steps` reaches both the owner and native EvalEnv counters.
Kinex sources are unchanged. Prepared inputs include `@kinex/core`,
`@kinex/setup` and the version file, with their source identities recorded.

## Development

- `src/rlebench2/`: CLI, preparation, job execution, workspace setup, and reporting.
- `src/rlebench2/agent_adapters/`: Harbor adapters, shared agent image, and public instruction guidance.
- `src/rlebench2/agent_adapters/kinex/`: Kinex adapter, authentication, workspace projection, launcher, and session evidence.
- `src/rlebench2/task_harness/`: benchmark configuration, Harbor task generation, image recipes, coordinator, and verifier shared by all families.
- `src/rlebench2/family_loader.py`: discover and load the build hooks in `tasks/taskNN/`.
- `tasks/task01/`: ten native RoboCasa tasks, protocol, and shared-runtime build hooks.
- `tasks/task02/`: all 40 LIBERO Spatial, Object, Goal and Long tasks and official initial-state protocol.
- `tasks/task03/`: all 50 native RoboTwin tasks with the Aloha-AgileX rig.
- `tasks/task04/`: 54 native RoboDojo catalog tasks; 42 ordinary tasks selected by default.
- `tasks/task05/`: ten BEHAVIOR activities and their scene/instance protocol.
- `third_party/`: companion sources and persistent assets.
- `generated/taskNN/`: generated Harbor packages, ignored by Git.
- `.local/`: preparation outputs; `jobs/`: execution evidence.

Run `make test` and `make lint`. GPU and model evaluations are separate checks.
See [Task 01](tasks/task01/README.md), [architecture](docs/architecture.md),
[task authoring](docs/task-authoring.md), and [validation](docs/validation.md).

For LIBERO, see [Task 02](tasks/task02/README.md): `make sim-libero`, then
`make task02`. These prepare images and tasks without launching evaluation.

For the native-device families, see [Task 03](tasks/task03/README.md) and
[Task 04](tasks/task04/README.md). Use `make sim-robotwin` or `make sim-robodojo`,
then the corresponding `make taskNN`. RoboDojo preparation requires existing
Isaac license acceptance and substantial image/asset storage.

See [native episode budgets](docs/task-budgets.md) for backend-specific horizons and their rationale.
