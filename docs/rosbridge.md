# Kinex with rosbridge

The `rosbridge` provider runs task02 (40 LIBERO tasks), task03 (50 RoboTwin tasks)
and task04 (42 RoboDojo tasks) with Kinex's ROS device interface. It uses the same
curated tasks, seeds, language assignments, native success criteria and control
budgets as those families' manifests. Provider identity remains `rosbridge` in
task metadata and results; these are distinct from RoboEnv and RoboBridge runs.

Use the frozen Kinex and rosbridge sources from the benchmark campaign, not an
arbitrary checkout of their current branches. The rosbridge runtime must support
bounded launch options (`max_steps`, `randomize`), private initialization metadata,
native episode/budget fields, and synchronized terminal-frame recording.
Preparation checks that Kinex and rosbridge use identical `Wait`
interfaces and that all selected tasks and robots exist in the provider catalog.
Changing rosbridge runtime sources requires rebuilding the simulator base.

## Companion versions and provenance

The [published source record](https://huggingface.co/datasets/RLE-Bench/kinex-benchmark-native-budget-with-robobridge/blob/4d9952bbbbd2e0e6f4138e34531a044f335d36ac/sources.json)
identifies the `kinex-rosbridge-20261026T210223Z` campaign under
`additional_campaigns`. It covers 40 LIBERO, 50 RoboTwin and 42 RoboDojo tasks.

| Companion | Base revision | Frozen content SHA-256 |
|---|---|---|
| Kinex | `f869c1dbd8431a2b166136ba5d3bb31e1813bc9a` | `238b4ce3cc122b7f777c31636d974b6a0fabb26a32b5ce7834fde9d63d217517` |
| rosbridge | `4932365fa9f59a0097d43cfca687dbc14dab39d2` | `5ebe4249b1ddf368ae12ac0b4f9b6443eb4747d02b9e5b66241110135ef258cb` |

These are campaign source identities: the rosbridge snapshot includes changes
that were uncommitted at execution time. Checking out its base revision alone
does not recover the runtime. Use the retained frozen source and prepared-image
receipts for exact reproduction; the Dataset source record is provenance, not
a source archive. The benchmark controls were subsequently committed in
rosbridge `fb5347cdf04404fcecea5ecdff505bb038551082`, but that later commit is
not the byte-identical campaign snapshot.

rosbridge `main` at `56b22b14653b96fa038561cb2f935f42472f8523` does not include
those controls. It cannot be substituted even though its `Wait` interface
matches. Source/catalog checks alone do not establish runtime compatibility.
This provider does not require programVLA or its runtime extensions.

## Prepare

Requires the normal RLE installation, Pixi on `PATH`, Docker Compose, and enough
storage for the selected simulator and its assets. Point explicitly to the
retained companion sources, and install that rosbridge CLI in the benchmark
environment. Do not replace an active development checkout to run these commands:

```sh
source .venv/bin/activate
export ROSBRIDGE_PROJECT=/path/to/frozen/rosbridge
export KINEX_PROJECT=/path/to/frozen/kinex
uv pip install --python .venv/bin/python -e "$ROSBRIDGE_PROJECT"
```

Preparation reuses an existing populated `third_party/rosbridge`, including a
symlink, even when `--rosbridge` names another source. Inspect that path first:
it must contain the required frozen companion. Preserve a different staging
copy separately before preparing; do not point it at an incompatible `main`.

An uncached RoboDojo image build reserves twice the asset size plus 40 GiB for
CUDA, Pixi and temporary layers. Check the filesystem backing the actual Docker
daemon, including the outer container's data mount when using nested Docker.

GPU rendering requires NVIDIA graphics libraries as well as device access. When
Docker itself runs inside a container, launch that outer container with
`NVIDIA_DRIVER_CAPABILITIES=all`; otherwise an EGL simulator may use Mesa despite
`nvidia-smi` showing the assigned GPU. Verify the actual simulator's NVIDIA
rendering context before admitting model runs.

Prepare the selected simulator's assets with rosbridge first. Use an asset volume
with sufficient free space, then keep the same `ROSBRIDGE_ASSET_ROOT` for image
preparation. The image build copies the completed cache and uses rosbridge's
locked Pixi environments and pinned sources; it does not relocate the host cache.
It may download missing dependencies and assets. Asset-seed adoption is a separate
rosbridge operation and is not needed here.

```sh
export ROSBRIDGE_ASSET_ROOT=/data/rosbridge-assets
rosbridge prepare libero --project "$ROSBRIDGE_PROJECT"
rlebench prepare-sim task02 --provider rosbridge --rosbridge "$ROSBRIDGE_PROJECT"
rlebench prepare task02 --provider rosbridge --rosbridge "$ROSBRIDGE_PROJECT" --kinex "$KINEX_PROJECT"

rosbridge prepare robotwin --project "$ROSBRIDGE_PROJECT"
rlebench prepare-sim task03 --provider rosbridge --rosbridge "$ROSBRIDGE_PROJECT"
rlebench prepare task03 --provider rosbridge --rosbridge "$ROSBRIDGE_PROJECT" --kinex "$KINEX_PROJECT"

rosbridge prepare robodojo --project "$ROSBRIDGE_PROJECT"
rlebench prepare-sim task04 --provider rosbridge --rosbridge "$ROSBRIDGE_PROJECT"
rlebench prepare task04 --provider rosbridge --rosbridge "$ROSBRIDGE_PROJECT" --kinex "$KINEX_PROJECT"
```

Preparation uses the `rosbridge` variant by default: generated tasks live in
`generated/taskNN-rosbridge`, receipts in `.local/prepared/taskNN-rosbridge`, and
simulator bases in `.local/simulators/rosbridge-SIMULATOR`. Existing taskNN outputs
are preserved. `--ids` can narrow task preparation. Explicit `--variant` and
`--kinex-ref` retain their usual source-freezing behavior.

The agent image prepares Kinex's independent ROS Python environment during the
build. The simulator keeps its own Pixi environment; RoboDojo additionally uses
its Python 3.11 native worker. No simulator dependencies enter the benchmark CLI
environment.

## Run

Use the existing Kinex OpenAI Codex subscription login described in
[agents and endpoints](agents.md). For GPT-6 Astra with high reasoning effort:

```sh
rlebench run generated/task02-rosbridge generated/task03-rosbridge generated/task04-rosbridge \
  -a kinex -m openai/gpt-6-astra -e openai/codex \
  --reasoning-effort high --device cuda:0 --dry-run

rlebench run generated/task02-rosbridge generated/task03-rosbridge generated/task04-rosbridge \
  -a kinex -m openai/gpt-6-astra -e openai/codex \
  --reasoning-effort high --device cuda:0 --name kinex-rosbridge-astra-high
```

The endpoint selects Pi's `openai-codex/gpt-6-astra` provider and reads Kinex's
OAuth record; it does not require an API key. Kinex and Codex CLI keep separate
login files, so Kinex must be logged in to the intended subscription account.
The second command calls the selected model. A single GPU runs tasks serially.
Model availability and credentials are endpoint-specific; `--dry-run` checks the
benchmark command without contacting the model. The adapter retains fresh
sessions, explicit model/effort records, and provider usage auditing.

## Protocol and evidence

### Native accounting

LIBERO uses initial-state index 0. Its five initialization steps remain included
in the 605-step manifest budget; rosbridge receives 600 controllable steps.
Nonzero LIBERO initial-state selectors are rejected. RoboTwin uses each task's
manifest seed and budget; expert-planning diagnostics are not an admission gate.
RoboDojo keeps its saved-layout seed mapping and resolves language targets from
the initialized scene before the agent starts.

The shared coordinator launches and stops the provider. The verifier reads only
private native outcomes, checks task/seed/budget/clock consistency, and rejects
resets or multiple native episodes. A valid native failure is still a measured
result. Recording completeness and provider usage are separate checks.

Each task has its own Compose network and signed DDS credentials. Agent
permissions cover public devices and Kinex's own frame services. They exclude
owner parameter reads, reset, spectator subscriptions and clock publication.
The private signing key and owner credentials never enter the agent export.
[ROS 2 DDS security](https://design.ros2.org/articles/ros2_dds_security.html)
defines this transport-level enforcement; an unsupported security runtime fails
startup rather than falling back to an unsecured graph.

The benchmark selects Cyclone DDS, whose security plugins are included in the
locked RoboStack environment. The packaged Fast DDS build lacks security support.
Both owner and agent enforce the same signed permissions with Cyclone DDS.

Default rosbridge spectator recordings are a live ROS pipeline and may drop frames.
The benchmark requests independent spectator views at 10 Hz, with 720-pixel
height and per-view widths of 720 for LIBERO or 960 for RoboTwin and RoboDojo.
The benchmark enables `record_sync`: stepped execution waits for every spectator
encoder to acknowledge each scheduled sample before advancing. A missing
acknowledgement fails the run after a bounded timeout. This changes wall time,
not native simulation time or control budgets. Shutdown captures and acknowledges
the terminal state before closing the ROS graph, without advancing simulation.
RLE validates finalized video metadata and decoding; these are live recordings,
not replay evidence. CPU tests, task generation, and synthetic ROS checks do not establish native simulator boot
or benchmark task success; validate the selected prepared images separately.
