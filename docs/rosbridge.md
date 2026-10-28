# Kinex with rosbridge

The `rosbridge` provider runs task02 (40 LIBERO tasks), task03 (50 RoboTwin tasks)
and task04 (42 RoboDojo tasks) with Kinex's ROS device interface. It uses the same
curated tasks, seeds, language assignments, native success criteria and control
budgets as those families' manifests. Provider identity remains `rosbridge` in
task metadata and results; these are distinct from RoboEnv and RoboBridge runs.

Use the Kinex `dev/topic` ROS implementation and the companion `stacx-lab/rosbridge`
with bounded launch options (`max_steps`, `randomize`) and private initialization
metadata. Preparation checks that Kinex and rosbridge use identical `Wait`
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
rosbridge prepare libero --project ../rosbridge
rlebench prepare-sim task02 --provider rosbridge
rlebench prepare task02 --provider rosbridge

rosbridge prepare robotwin --project ../rosbridge
rlebench prepare-sim task03 --provider rosbridge
rlebench prepare task03 --provider rosbridge

rosbridge prepare robodojo --project ../rosbridge
rlebench prepare-sim task04 --provider rosbridge
rlebench prepare task04 --provider rosbridge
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

### Optional runtime extensions

The optional `extension` benchmark field installs an external runtime adapter
without changing rosbridge or Kinex. The programVLA adapter supplies B0 (frozen
VLA), B1 (pure Kinex) and B2 (Kinex calling VLA). Prepare each in an isolated
variant with `--extension-wheel`, and use the matching generated taskset and
agent. B0 uses `programvla.integrations.baseline_agent:FrozenVLAAgent`; B1/B2 use
the ordinary Kinex adapter. This preserves Harbor jobs, native step limits,
initialization selectors, curated goals, ROS security and owner-side grading.
There is no planner-decision cap. A bounded VLA call consumes the same episode
budget rather than starting a new one.

programVLA owns its executor, action adapter and separate policy image. The
policy receives RGB data over a private Compose network; the agent has no
connection to that network or mount of model weights. Its ROS permissions are
generated from the method's public profiles. Predicted chunks, executed actions,
call inputs/returns and policy identity are retained as private native evidence.
See the [programVLA guide](https://github.com/stacx-lab/programVLA) for preparation and job commands.

An extension is explicitly selected in the benchmark configuration:

```yaml
extension:
  adapter: programvla.integrations.rlebench:Integration
  options:
    method: B2
```

The adapter package must be installed in the preparation environment. Pass its
wheel with `--extension-wheel` and use an isolated `--variant`. Preparation freezes
the wheel and derived images; changing its contents requires a new variant.
Extensions are supported only for rosbridge LIBERO. Ordinary provider runs omit
both fields and keep the existing runtime. Native grading remains in the verifier.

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
