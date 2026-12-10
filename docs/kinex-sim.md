# Kinex with Kinex-Sim

All families run on the [Kinex-Sim](https://github.com/stacx-lab/kinex-sim) checkout with Kinex's
ROS device interface: task01 (RoboCasa), task02 (LIBERO), task03 (RoboTwin), task04
(RoboDojo) and task05 (BEHAVIOR). Kinex-Eval owns task language policy, seeds and
verification; Kinex-Sim owns simulation, device endpoints, step limits and native verdicts.

## Kinex-Sim runtime

The coordinator uses Kinex-Sim's embedding API, `kinex_sim.runs.api.launch`,
`describe`, `stop` and `judge`:

| Contract | Use |
|---|---|
| Catalog `max_steps` | Each task's step limit, upstream's evaluation horizon, in Kinex-Sim's `simulators/<sim>/tasks.toml`. Preparation copies the catalog into the inventory; generation writes each task's limit into its package and agent instructions, and a selected task without one fails preparation. Manifests state no limits. |
| `execution_mode=stepped`, `early_stop=true` | Kinex-Sim ends a stepped episode at its catalog limit (a realtime one has none) and, with early stop, where the native evaluator ends it: the manifests' `stop_on_success` |
| `seed`, `scene`, `configuration` | The episode; RoboCasa's split is its `scene` |
| `record`, `record_size` | A recording at 720×720 for LIBERO and 960×720 otherwise; Kinex-Sim makes every stepped recording synchronous and ends it with the final state |
| `describe` | After launch and before any model call: the task and seed, the instructions, and under `episode` the execution mode, control period, step limit, options, backend `initialization`, recording settings, catalog task and upstream revision. The coordinator checks every field against the episode spec, keeps the description as `episode-description.json` owner evidence, and gives the agent only its instructions |
| `episode-results.jsonl` (`judge`) | One terminal record: native verdict, steps, world time and, for RoboCasa, the kitchen |

For task04, the description supplies `detailed_instruction`, the agent's only task
instruction (its short `instruction` stays in the owner's evidence), and the native source revision, which the
coordinator checks against the prepared simulator's before model use. RoboDojo episodes also use its `*_random` variants,
and the coordinator checks the saved-layout identity (`layout_file`, `layout_sha256`,
`native_eval_seed`) in the described `initialization`. When the agent ends an episode
before its step limit, Kinex-Sim makes RoboDojo's native final check at once, as upstream's
`EvalEnv.run_eval` does for a policy that returns early; the verifier requires the record's
`final_checked`. Wait replies say only that the episode ended, never why; the agent can no
longer act once it has.

Instruction bindings read their values from the native instruction. The described
`initialization` is checked per backend: LIBERO's initial state and frame count,
the RoboDojo layout, the RoboTwin native seed (equal to the requested one: no seed
substitution), the BEHAVIOR public test instance and the RoboCasa kitchen within
the split.
Preparation fails if Kinex and Kinex-Sim differ on the `Now`, `Wait` or `Json` services or the `Json` action or if the
prepared inventory lacks a curated task or robot.

## Prepare

Install the sibling Kinex-Sim CLI with `make install`, then prepare assets with
Kinex-Sim and keep the same `KINEX_SIM_ASSET_ROOT` for the image build. The image
copies the completed cache and runs Kinex-Sim's locked Pixi preparation:

```sh
export KINEX_SIM_ASSET_ROOT=/data/kinex-sim-assets
kinex-sim prepare robocasa && kinex-eval prepare-sim task01 && kinex-eval prepare task01
kinex-sim prepare libero   && kinex-eval prepare-sim task02 && kinex-eval prepare task02
kinex-sim prepare robotwin && kinex-eval prepare-sim task03 && kinex-eval prepare task03
kinex-sim prepare robodojo && kinex-eval prepare-sim task04 && kinex-eval prepare task04
export KINEX_SIM_BEHAVIOR_ACCEPT_LICENSE=YES
kinex-sim prepare behavior && kinex-eval prepare-sim task05 && kinex-eval prepare task05
```

`--kinex-sim PATH` and `--kinex PATH` override the sibling checkouts. Preparation
links `third_party/kinex-sim` to the Kinex-Sim checkout, and each preparation freezes
Kinex under `.local/prepared/`. Neither step pins a version or hashes companion code:
both build from the checkouts as they are, every time, so after Kinex-Sim changes
run `prepare-sim` and then `prepare`. `prepare` refuses Kinex and Kinex-Sim ROS
interface definitions that differ, and each episode records the upstream revision its
simulator runs.
Simulator receipts live in `.local/simulators/kinex-sim-BACKEND`, generated tasks in
`generated/taskNN`.

RoboDojo and BEHAVIOR use Isaac Sim images; a build reserves twice the
asset size plus 40 GiB. Check the filesystem backing the actual Docker daemon.
When Docker runs inside a container, launch that outer container with
`NVIDIA_DRIVER_CAPABILITIES=all`; otherwise EGL simulators may use Mesa.

## Kinex-Sim options

A run passes Kinex-Sim's own options through with `--sim-KEY VALUE`; Kinex-Eval does not interpret them. The
episode's owner lays them over each generated episode and hands them to Kinex-Sim, which refuses what it does
not take:

```sh
kinex-eval run task01 -m openai/MODEL -e openai/codex --device cuda:0 \
  --sim-config v10 --sim-seed 20 21 --sim-execution-mode stepped
```

| Option | Goes to |
|---|---|
| `--sim-config NAME` | Kinex-Sim's launch and setup: a configuration its simulator declares, such as a library version (basic's devices with that version's `.kinex/lib` and `.kinex/skills`) |
| `--sim-seed N` | Kinex-Sim's launch and setup, as Kinex-Sim's own seed (RoboDojo: the saved layout). Single-episode protocols only |
| `--sim-execution-mode stepped\|realtime` | the launch. A realtime world has no step budget: the episode is described and judged without one |
| a scene option the simulator declares, such as `--sim-split`, `--sim-layout-id`, `--sim-style-id` | the launch's scene |
| any other `--sim-KEY` | the launch, as option `KEY` |

Several values of a key run every combination, each as its own job named after the values (`NAME-seed-20`).
Without an option an episode runs as generated: stepped, with the manifest's seeds and `environment`. The
configuration needs no image of its own, only a simulator image whose Kinex-Sim declares it. Each episode's
verifier keeps the options and the episodes they gave in `protocol.json` (`sim`, `episode_specs`), and
`summarize` reports each configuration as a separate cohort. With a run's seed, RoboDojo's planned layout no
longer applies: the result records the layout file and hash Kinex-Sim loaded.

## Run

Use the Kinex OpenAI Codex subscription login described in
[models and endpoints](models.md):

```sh
kinex-eval run task02 --ids libero/libero-10-01 -m openai/MODEL \
  -e openai/codex --reasoning-effort high --device cuda:0 --dry-run
```

Remove `--dry-run` to call the selected model. A single GPU runs tasks serially.

## Protocol and evidence

The shared coordinator launches and stops the run. The verifier reads only private
native outcomes, checks them against Kinex-Sim's description (task, seed, step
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

Spectator views are recorded at 10 Hz with 720-pixel height. Kinex-Sim holds a stepped
world until the recorder has every frame and ends each recording with the final state;
this changes wall time, not native simulation time or step limits. Kinex-Eval validates
finalized video metadata and decoding; these are live recordings, not replay
evidence. CPU tests, task generation and synthetic ROS checks do not establish
native simulator boot or task success; validate prepared images separately.

RoboCasa task01 uses `independent-evaluation-v1`: each configured seed becomes
a separate single-episode Harbor task. Its initialized native language replaces
the catalog preview before the first model call, followed by the short RoboCasa
prompt. Episodes use Kinex-Sim's default rig, `basic`: absolute joint targets
for the arm and torso, grip targets, base velocity and RGB-D cameras. The manifest
supplies the target scene split and seeds 20 and 21, Kinex-Sim's catalog the per-task
horizon; the verifier checks the recorded split, kitchen IDs and 20 Hz control clock. See
[task01](../tasks/task01/README.md) and [task04](../tasks/task04/README.md).
