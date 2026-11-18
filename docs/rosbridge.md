# Kinex with rosbridge

The `rosbridge` provider runs task01 (50 RoboTwin tasks), task02 (50 RoboTwin Hard
tasks) and task03 (RoboTwin 2.0-Plus, 400 task/configuration entries) with Kinex's
ROS device interface. It uses the curated tasks, seeds, language assignments,
native success criteria and control budgets of those families' manifests.
Provider identity is `rosbridge` in task metadata and results.

Use the Kinex ROS implementation and the companion `stacx-lab/rosbridge`
with bounded launch options (`max_steps`, `randomize`, `early_stop`) and private
initialization metadata. Preparation checks that Kinex and rosbridge use identical `Wait`
interfaces and that all selected tasks and robots exist in the provider catalog.
Changing rosbridge runtime sources requires rebuilding the simulator base.

## Prepare

Requires the normal RLE installation, Pixi on `PATH`, Docker Compose, and enough
storage for the selected simulator and its assets. Place companions at `../kinex`
and `../rosbridge`. Install the small rosbridge CLI in the benchmark environment:

```sh
source .venv/bin/activate
uv pip install --python .venv/bin/python -e ../rosbridge
```

An uncached simulator image build reserves twice the asset size plus 8 GiB for
Pixi and temporary layers. Check the filesystem backing the actual Docker daemon,
including the outer container's data mount when using nested Docker.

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
rosbridge prepare robotwin --project ../rosbridge
rlebench prepare-sim task01
rlebench prepare task01
```

Preparation uses the `rosbridge` variant by default: generated tasks live in
`generated/taskNN-rosbridge`, receipts in `.local/prepared/taskNN-rosbridge`, and
simulator bases in `.local/simulators/rosbridge-SIMULATOR`. `--ids` can narrow task
preparation. Explicit `--variant` and
`--kinex-ref` retain their usual source-freezing behavior.

The agent image prepares Kinex's independent ROS Python environment during the
build. The simulator keeps its own Pixi environment. No simulator dependencies
enter the benchmark CLI environment.

## Run

Use the existing Kinex OpenAI Codex subscription login described in
[agents and endpoints](agents.md). For GPT-6 Astra with high reasoning effort:

```sh
rlebench run task01 -a kinex -m openai/gpt-6-astra -e openai/codex \
  --reasoning-effort high --device cuda:0 --dry-run

rlebench run task01 -a kinex -m openai/gpt-6-astra -e openai/codex \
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

### Optional runtime extensions

The optional `extension` field loads an installed adapter that augments the
agent workspace and prepared images. The harness retains task selection, native
step limits, initialization, ROS security and owner-side grading. Extensions are
available to every family; each adapter declares
its own model and embodiment requirements.

programVLA adds one Kinex-managed model device: a released VLA (images and the task
instruction) or progvla (also the current and target TCP poses). The prompt is
unchanged and the agent decides whether to call it. Each call returns a fixed
160 ms of rosbridge-native commands, which the agent's `exec` script publishes
before advancing the world clock; the device description states the request
fields, execution and, for progvla, the stopping rule. Executed ticks consume the
current episode's control budget. Pure Kinex uses the ordinary manifest without an
extension.

The public episode directory, located through `/run/rlebench/public/current.json`,
contains ROS device profiles and `instruction.json`. The model device writes its
inputs and predictions to its trace directory; executed commands come from the
agent session and recording. The simulator still enforces the native episode step limit.

The programVLA extension uses the following configuration structure. Replace the
empty mapping with the model device settings described in the
[programVLA setup guide](https://github.com/stacx-lab/programVLA/blob/main/doc/usage.md):

```yaml
extension:
  adapter: programvla.integrations.rlebench:Integration
  options:
    device: {}        # Backend, checkpoints and inference environment.
    model_image: sha256:...  # Prepared policy dependencies.
    mounts: []        # Read-only model artifact mounts.
```

Install the adapter package in the preparation environment, pass its wheel with
`--extension-wheel`, and select an isolated `--variant`. Preparation freezes the
wheel and derived images; changing its contents requires a new preparation.
Policy dependencies and read-only weights are available in the agent container.
The simulator retains its normal lifecycle and grading. Policy inputs and outputs
are collected with agent logs; native verdicts remain separate owner evidence.

Standalone programVLA evaluation uses the official RoboTwin evaluator with RLE
catalog instructions. It is launched through programVLA's official-evaluation
adapter, outside Harbor agent jobs. Its expert admission and variable-duration
native trajectories differ from the agent conditions' rosbridge protocol.

### RoboTwin 2.0-Plus

[Task03](../tasks/task03/README.md) exposes 50 tasks across eight configurations
as 400 explicit catalog entries. Prepare its pinned source and complete assets
with `rosbridge prepare robotwin-plus`, followed by `rlebench prepare-sim task03`
and `rlebench prepare task03`.

Plus uses native perturbed RGB observations and episode language. Each condition
retains its own task identity; task01 continues to select standard RoboTwin 2.0.
The same Kinex model-device extension can be selected for task03 when its policy
supports the observation and action contracts. Source support and CPU validation
do not establish native evaluation results.

Task03 also provides `manifest-rle.yaml` for explicit RLE goals across all 400
entries, including the language configuration. Prepare it with `--variant rle
--config tasks/task03/manifest-rle.yaml` and run `generated/task03-rle`.
This replaces the R1/R2/R3 wording and is reported separately from native Plus.

[Task02](../tasks/task02/README.md) provides 50 Hard tasks with the same RLE goal
semantics and explicit `-hard` IDs selecting `demo_randomized`. Prepare its
simulator with `rlebench prepare-sim task02`, then use
`rlebench prepare task02 --variant rle` and run
`generated/task02-rle`. Both task01 and task02 use the standard RoboTwin simulator
image; refresh that image to include the Hard catalog and new object bindings.

### Native accounting

RoboTwin uses each task's manifest seed and budget; expert-planning diagnostics
are not an admission gate. Episodes launch with `early_stop`, which for RoboTwin
ends an episode at its first native success; the step limit is reported as
`step_limit`.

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
height and 960-pixel width.
The benchmark enables `record_sync`: stepped execution waits for every spectator
encoder to acknowledge each scheduled sample before advancing. A missing
acknowledgement fails the run after a bounded timeout. This changes wall time,
not native simulation time or control budgets. Shutdown captures and acknowledges
the terminal state before closing the ROS graph, without advancing simulation.
RLE validates finalized video metadata and decoding; these are live recordings,
not replay evidence. CPU tests, task generation, and synthetic ROS checks do not establish native simulator boot
or benchmark task success; validate the selected prepared images separately.
