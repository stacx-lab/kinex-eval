# Kinex with kinex-sim

All families run on [kinex-sim](https://github.com/stacx-lab/kinex-sim) with Kinex's
ROS device interface: task01 (RoboCasa), task02 (LIBERO), task03 (RoboTwin), task04
(RoboDojo), task05 (BEHAVIOR) and task06 (RoboDojo with OpenRUA settings).
kinex-eval owns task language policy, seeds and verification; kinex-sim owns
simulation, device endpoints, step limits and native verdicts.

## kinex-sim runtime

The coordinator uses kinex-sim's embedding API, `kinex_sim.runs.api.launch`,
`describe`, `stop` and `judge`:

| Contract | Use |
|---|---|
| Catalog `max_steps` | Each task's step limit, upstream's evaluation horizon, in kinex-sim's `simulators/<sim>/tasks.toml`. Preparation copies the catalog into the inventory; generation writes each task's limit into its package and agent instructions, and a selected task without one fails preparation. Manifests state no limits. |
| `execution_mode=stepped`, `early_stop=true` | kinex-sim ends a stepped episode at its catalog limit (a realtime one has none) and, with early stop, where the native evaluator ends it: the manifests' `stop_on_success` |
| `seed`, `scene`, `configuration` | The episode; RoboCasa's split is its `scene` |
| `record`, `record_size` | A recording at 720×720 for LIBERO and 960×720 otherwise; kinex-sim makes every stepped recording synchronous and ends it with the final state |
| `describe` | After launch and before any model call: the task and seed, the instructions, and under `episode` the execution mode, control period, step limit, options, backend `initialization`, recording settings, catalog task and upstream revision. The coordinator checks every field against the episode spec, keeps the description as `episode-description.json` owner evidence, and gives the agent only its instructions |
| `episode-results.jsonl` (`judge`) | One terminal record: native verdict, steps, world time and, for RoboCasa, the kitchen |

For task06, the description supplies both `instruction` and `detailed_instruction`
and the native source revision, which the coordinator checks against the task06
pin before model use. OpenRUA also uses RoboDojo's `*_random` variants and checks
the saved-layout identity (`layout_file`, `layout_sha256`, `native_eval_seed`) in the
described `initialization`. When the agent ends an episode before its step limit,
kinex-sim makes RoboDojo's native final check, as upstream does at the limit; the
coordinator requires the record's `final_checked`. Wait replies say why an episode
ended; the agent can no longer act once it has.

The GPT-6.2 Astra `move` series used sampling seed 0 and both layout slots
across 42 tasks (84 episodes). It used rosbridge `9475887` with local evaluation
patches for recorder synchronization, evaluation options and owner evidence
exports. The GPT-6 Astra row used a patched `9862b78` checkout. The published
[per-variant source and image identities](https://huggingface.co/datasets/stacx-lab/kinex-benchmark-robodojo-robocasa/blob/7e50e22b2ccebefed189dbe15b5b741e2f7aab16/v7/robodojo-move-seed0/presentation/sources.json)
identify the frozen inputs for each model row.

Instruction bindings read their values from the native instruction. The described
`initialization` is checked per backend: LIBERO's initial state and frame count,
the RoboDojo layout, the RoboTwin native seed (equal to the requested one: no seed
substitution), the BEHAVIOR public test instance and the RoboCasa kitchen within
the split.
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

## kinex-sim options

A run passes kinex-sim's own options through with `--sim-KEY VALUE`; kinex-eval does not interpret them. The
episode's owner lays them over each generated episode and hands them to kinex-sim, which refuses what it does
not take:

```sh
kinex-eval run task01 -a kinex -m openai/MODEL -e openai/codex --device cuda:0 \
  --sim-config v10 --sim-seed 20 21 --sim-execution-mode stepped
```

| Option | Goes to |
|---|---|
| `--sim-config NAME` | kinex-sim's launch and setup: a configuration its simulator declares, such as a library version (basic's devices with that version's `.kinex/lib` and `.kinex/skills`) |
| `--sim-seed N` | kinex-sim's launch and setup, as kinex-sim's own seed (RoboDojo: the saved layout). Single-episode protocols only |
| `--sim-execution-mode stepped\|realtime` | the launch. A realtime world has no step budget: the episode is described and judged without one |
| a scene option the simulator declares, such as `--sim-split`, `--sim-layout-id`, `--sim-style-id` | the launch's scene |
| any other `--sim-KEY` | the launch, as option `KEY` |

Several values of a key run every combination, each as its own job named after the values (`NAME-seed-20`).
Without an option an episode runs as generated: stepped, with the manifest's seeds and `environment`. The
configuration needs no image of its own, only a simulator image whose kinex-sim declares it. Each episode's
verifier keeps the options and the episodes they gave in `protocol.json` (`sim`, `episode_specs`), and
`summarize` reports each configuration as a separate cohort. With a run's seed, RoboDojo's planned layout no
longer applies: the result records the layout file and hash kinex-sim loaded.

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
native outcomes, checks them against kinex-sim's description (task, seed, step
limit, control period, backend initialization), and accepts one native episode per run. A valid native failure is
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

Spectator views are recorded at 10 Hz with 720-pixel height. kinex-sim holds a stepped
world until the recorder has every frame and ends each recording with the final state;
this changes wall time, not native simulation time or step limits. kinex-eval validates
finalized video metadata and decoding; these are live recordings, not replay
evidence. CPU tests, task generation and synthetic ROS checks do not establish
native simulator boot or task success; validate prepared images separately.

RoboCasa task01 uses `independent-evaluation-v1`: each configured seed becomes
a separate single-episode Harbor task. Its initialized native language replaces
the catalog preview before the first model call, followed by the short RoboCasa
prompt. Episodes use kinex-sim's default rig: arm `move` and gripper
`grasp`/`release` goals on upstream's OSC controller, torso lift, base velocity,
RGB-D cameras and the rig's shipped `kinex.lib.perception`. The manifest
supplies the scene split and per-task horizon; the verifier checks the recorded split,
kitchen IDs and 20 Hz control clock. See [task01](../tasks/task01/README.md).
