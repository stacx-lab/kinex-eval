# Kinex with kinex-sim

All families run on [kinex-sim](https://github.com/stacx-lab/kinex-sim) with Kinex's
ROS device interface: task01 (RoboCasa), task02 (LIBERO), task03 (RoboTwin), task04
(RoboDojo), task05 (BEHAVIOR) and task06 (RoboDojo with OpenRUA settings).
kinex-eval owns task language policy, seeds, budgets
and verification; kinex-sim owns simulation, device endpoints and native verdicts.

## kinex-sim runtime

The coordinator uses kinex-sim's embedding API, `kinex_sim.runs.api.launch`,
`stop` and `judge`. The runtime must accept these launch options and records:

| Contract | Use |
|---|---|
| `max_steps`, `randomize` | Native control budget and fixed initialization (LIBERO uses `randomize=false`) |
| `record_sync`, `record_final_frame` | Stepped execution waits for every spectator sample; shutdown retains the terminal frame |
| `record_size` | 720×720 views for LIBERO, 960×720 for the other simulators |
| `episode-initialization.json` | Task, seed, budget, control period and backend metadata |
| `episode-results.jsonl` | One terminal record with the effective `max_steps` |
| `early_stop=true`, `verifier_feedback=false`, `finalize_on_stop=true` | task06 uses native termination, neutral public end messages, and native final checks on external stops |
| `configuration` | Selects the same rig for simulator launch and public workspace export. Task04 selects `basic` for joint targets. Task06 uses the default arm and gripper goals. |

For task06, initialization metadata supplies both `instruction` and
`detailed_instruction`, the selected layout filename and hash, and the native
source revision. Generation checks the simulator manifest against the task06
revision pin. The coordinator checks the loaded revision before model use.
Terminal records carry the private native verdict and `final_checked`.

The GPT-6.2 Astra `move` series used sampling seed 0 and both layout slots
across 42 tasks (84 episodes). It used rosbridge `9475887` with local evaluation
patches for recorder synchronization, evaluation options and owner evidence
exports. The GPT-6 Astra row used a patched `9862b78` checkout. The published
[per-variant source and image identities](https://huggingface.co/datasets/stacx-lab/kinex-benchmark-robodojo-robocasa/blob/7e50e22b2ccebefed189dbe15b5b741e2f7aab16/v7/robodojo-move-seed0/presentation/sources.json)
identify the frozen inputs for each model row.

Backend metadata supplies the public language assignments that instruction bindings
read (RoboCasa, RoboTwin, RoboDojo) and the initialization the verifier checks:
LIBERO's initial state and frame count, the RoboDojo saved layout, the requested
RoboTwin seed and the BEHAVIOR public test instance.
Preparation fails if Kinex and kinex-sim differ on the `Now`, `Wait` or `Json` services or the `Json` action or if the
prepared inventory lacks a curated task or robot.

## Prepare

Install the sibling kinex-sim CLI with `make install`, then prepare assets with
kinex-sim and keep the same `KINEX_SIM_ASSET_ROOT` for the image build. The image
copies the completed cache and runs kinex-sim's locked Pixi preparation:

```sh
export KINEX_SIM_ASSET_ROOT=/data/kinex-sim-assets
kinex-sim prepare robocasa && kinex-eval prepare-sim task01 && kinex-eval prepare task01
kinex-sim prepare libero   && kinex-eval prepare-sim task02 && kinex-eval prepare task02
kinex-sim prepare robotwin && kinex-eval prepare-sim task03 && kinex-eval prepare task03
kinex-sim prepare robodojo && kinex-eval prepare-sim task04 && kinex-eval prepare task04
export KINEX_SIM_BEHAVIOR_ACCEPT_LICENSE=YES
kinex-sim prepare behavior && kinex-eval prepare-sim task05 && kinex-eval prepare task05
```

`--kinex-sim PATH` and `--kinex PATH` override the sibling checkouts. The first
preparation stages kinex-sim into `third_party/kinex-sim` and reuses that snapshot,
including a symlink, afterwards; remove it to adopt a new kinex-sim source, then
rerun `prepare-sim`. Kinex is frozen per preparation under `.local/prepared/`.
Simulator receipts live in `.local/simulators/kinex-sim-BACKEND`, generated tasks in
`generated/taskNN`.

RoboDojo and BEHAVIOR use Isaac Sim images; an uncached build reserves twice the
asset size plus 40 GiB. Check the filesystem backing the actual Docker daemon.
When Docker runs inside a container, launch that outer container with
`NVIDIA_DRIVER_CAPABILITIES=all`; otherwise EGL simulators may use Mesa.

## Run

Use the existing Kinex OpenAI Codex subscription login described in
[agents and endpoints](agents.md):

```sh
kinex-eval run task02 --ids libero/libero-10-01 -a kinex -m openai/gpt-6-astra \
  -e openai/codex --reasoning-effort high --device cuda:0 --dry-run
```

Remove `--dry-run` to call the selected model. A single GPU runs tasks serially.

## Protocol and evidence

The shared coordinator launches and stops the run. The verifier reads only private
native outcomes, checks the task, seed, budget, control period and backend
initialization, and accepts one native episode per run. A valid native failure is
a measured result; an episode ended by a simulator error is invalid evidence.
BEHAVIOR results also report the evaluator's `q_score`.

Each task has its own Compose network and signed DDS credentials. Agent
permissions cover public device operations, read access to the domain clock and Kinex frame topics. Exported
ROS actions grant the goal, result and cancel services plus feedback and status
subscriptions for that action endpoint. The permissions exclude
owner parameter reads, reset, spectator subscriptions and clock publication.
The private signing key and owner credentials never enter the agent export.
[ROS 2 DDS security](https://design.ros2.org/articles/ros2_dds_security.html)
defines this enforcement; both owner and agent use Cyclone DDS with the same
signed permissions, and an unsupported security runtime fails startup.

Spectator views are recorded at 10 Hz with 720-pixel height. Synchronized recording
changes wall time, not native simulation time or control budgets. kinex-eval validates
finalized video metadata and decoding; these are live recordings, not replay
evidence. CPU tests, task generation and synthetic ROS checks do not establish
native simulator boot or task success; validate prepared images separately.

RoboCasa task01 uses `independent-evaluation-v1`: each configured seed becomes
a separate single-episode Harbor task. Its initialized native language replaces
the catalog preview before the first model call, followed by the short RoboCasa
prompt. Episodes use kinex-sim's default rig: OSC flange-pose
arm, torso lift, base velocity, gripper target and RGB cameras. The manifest
supplies the scene split and per-task horizon; the verifier checks the recorded split,
kitchen IDs and 20 Hz control clock. See [task01](../tasks/task01/README.md).
