# Kinex with Kinex-Sim

All families run on the [Kinex-Sim](https://github.com/stacx-lab/kinex-sim) checkout with Kinex's
ROS device interface: task01 (RoboCasa), task02 (LIBERO), task03 (RoboTwin), task04
(RoboDojo), task05 (BEHAVIOR), [task06 (HandsOn)](../tasks/task06/README.md), task07
(RoboTwin Hard) and task08 (RoboTwin 2.0-Plus). Kinex-Eval owns task language policy, seeds and
verification; Kinex-Sim owns simulation, device endpoints, step limits and native verdicts.

A family with `instruction_source: launch` (task07, task08) offers both its reviewed
goals and the native instructions: every run names one with `kinex-eval run
--instructions catalog|native`, which reaches the owner as `KINEX_EVAL_INSTRUCTIONS`
(its Compose file refuses to start without it), and each verified result names it.
task08 needs a Kinex-Sim with the `robotwin-plus` simulator; preparation fails without it.

## Integration boundary

Kinex-Eval and Kinex-Sim should stay as independent as their public API allows.
For an existing benchmark, a Kinex-Sim change that preserves that API should
require no edits to Kinex-Eval. Rebuild the prepared images and tasks to pick
up the new simulator code.

- Kinex-Sim owns the available configurations, aliases, defaults, device profiles
  and workspace contents. It validates names during setup.
- Kinex-Eval forwards the requested name unchanged. A run option takes precedence
  over `environment.configuration` in the manifest. When both are absent, the
  simulator chooses its default. Eval uses the configuration returned by
  `setup()` for launch and verification.
- Build agent permissions from the exported public operations and keep reset
  owner-only. Keep protocol rules such as trial counts and seed selection in
  Eval. Avoid inspecting simulator implementation files, maintaining lists of
  supported names or inferring device capabilities from a configuration name.

## Kinex-Sim runtime

The coordinator calls `kinex_sim.catalog.robots.setup()` for each episode.
Kinex-Sim resolves the robot and configuration for that task and seed and exports
the workspace. The coordinator then uses `kinex_sim.runs.api.launch`, `describe`,
`stop` and `judge` to run and verify the episode.

| Contract | Use |
|---|---|
| Catalog `max_steps` | Preparation reads each task's step limit from `kinex_sim.catalog.tasks()`. Generation writes it into the task package. Agents read it from `world.now()`. |
| `execution_mode=stepped`, `early_stop=true` | Kinex-Sim ends a stepped episode at its catalog limit (a realtime one has none) and, with early stop, where the native evaluator ends it: the manifests' `stop_on_success` |
| `seed`, `scene`, `configuration` | The episode; RoboCasa's split is its `scene` |
| `record`, `record_size` | A recording at 720×720 for LIBERO and 960×720 otherwise; Kinex-Sim makes every stepped recording synchronous and ends it with the final state |
| `describe` | After launch and before any model call: the task and seed, the instructions, and under `episode` the execution mode, control period, step limit, options, backend `initialization`, recording settings, catalog task and upstream revision. The coordinator checks every field against the episode spec, keeps the description as `episode-description.json` owner evidence, and gives the agent only its instructions |
| `episode-results.jsonl` (`judge`) | One terminal record: native verdict, steps, world time and, for RoboCasa, the kitchen |

For task04, the description supplies both `instruction` and `detailed_instruction`
and the native source revision, which the coordinator checks against the prepared
simulator's before model use. RoboDojo episodes also use its `*_random` variants,
and the coordinator checks the saved-layout identity (`layout_file`, `layout_sha256`,
`native_eval_seed`) in the described `initialization`. When the agent ends an episode
before its step limit, Kinex-Sim makes RoboDojo's native final check at once, as upstream's
`EvalEnv.run_eval` does for a policy that returns early; the verifier requires the record's
`final_checked`. Wait replies say only that the episode ended, never why; the agent can no
longer act once it has.

Instruction bindings read their values from the public `context` Kinex-Sim states
beside its instructions, such as RoboTwin's object descriptions, or, for a binding
that names itself, from the native instruction the simulator bound. A goal that binds
scene facts fails before the agent starts when the simulator states no context. The described
`initialization` is checked per backend: LIBERO's initial state and frame count,
the RoboDojo layout, the RoboTwin native seed (seed k is upstream evaluation's k-th
screened scene, from Kinex-Sim's seed table), the BEHAVIOR public test instance and the RoboCasa kitchen within
the split.
Preparation requires each selected task to have an entry and a step limit in the
prepared inventory. Kinex-Sim validates configuration names during episode setup.

For HandsOn the launch seed is the candidate index. The owner checks `native_seed`
in both initialization and terminal evidence against the expected public seed.
Task06 fixes candidate seeds and execution settings. It accepts any simulator
configuration by name. Its run plan records the requested configuration for
resume, and each episode records the configuration resolved by Kinex-Sim.

## Prepare

HandsOn bundles its assets and runs full Kinex-Sim preparation during the build.
Run `kinex-eval prepare-sim task06` and `kinex-eval prepare task06` directly.
The external asset instructions below apply to the other families.

Install the sibling Kinex-Sim CLI with `make install` and activate the virtual
environment. By default Kinex-Eval finds assets in the selected Kinex-Sim checkout
under `.runtime/assets/<simulator>`. If that directory is already prepared, go
straight to `prepare-sim`. For a fresh checkout, prepare the selected simulator once.

```sh
# From kinex-eval, for example with RoboDojo
kinex-sim prepare robodojo --project ../kinex-sim
kinex-eval prepare-sim task04
kinex-eval prepare task04
```

For other families use `robocasa` with `task01`, `libero` with `task02`, `robotwin`
with `task03` (both its Clean and Hard plans) and `task07`, `robotwin-plus` with `task08` (its assets are the
`robotwin` store), or `behavior` with `task05`. BEHAVIOR requires an operator who has
accepted its license to set `KINEX_SIM_BEHAVIOR_ACCEPT_LICENSE=YES`.

Use `prepare-sim --kinex-sim PATH` to select another checkout. If using a separate
asset store, set `KINEX_SIM_ASSET_ROOT` to its parent directory containing the
simulator subdirectories for both host preparation and `prepare-sim`. The selected
path must be accessible to the Docker daemon. The image build sends only code and
tools to Docker. A temporary offline container mounts the existing assets read-only
to link them and check readiness. Missing or incomplete assets must be prepared on
the host. The agent has no asset mount.

The simulator deployment records the absolute host path. Keep that directory available
while running tasks. After moving the assets, changing Kinex-Sim, or upgrading from
images with embedded assets, rerun `prepare-sim` and then `prepare` to regenerate
the image and Compose files. Changes to Kinex or Kinex-Eval only require `prepare`.
Use `prepare --kinex PATH` to select a different agent checkout. Simulator receipts
live in `.local/simulators/kinex-sim-BACKEND` and tasks in `generated/taskNN`.
Cleaning these outputs leaves the host asset store intact.

The Docker storage preflight allows 40 GiB for Isaac Sim runtime layers and dependencies
or 8 GiB for the other backends. Shared assets occupy space only in their host store.
When Docker runs inside a container, launch that outer container with
`NVIDIA_DRIVER_CAPABILITIES=all`; otherwise EGL simulators may use Mesa.

## Kinex-Sim options

Every shipped task family leaves the device configuration to its simulator.
The episode owner applies `--sim-KEY VALUE` options to each generated episode
before launch. Task06 accepts only `--sim-config` among simulator overrides
to preserve its protocol schedule.

```sh
kinex-eval run task01 -m openai/MODEL -e openai/codex --device cuda:0 \
  --sim-config v10 --sim-seed 20 21 --sim-execution-mode stepped
```

| Option | Goes to |
|---|---|
| `--sim-config NAME` | Kinex-Sim's launch and setup: a configuration its simulator declares, such as a library version (basic's devices with that version's `.kinex/lib` and `.kinex/skills`) |
| `--sim-seed N` | Kinex-Sim's launch and setup, as Kinex-Sim's own seed (RoboDojo: the saved layout). Single-episode protocols only |
| `--sim-execution-mode stepped\|realtime` | the launch. A realtime world has no step budget: the episode is described and judged without one. A family whose prompt announces the stepped clock and the stop on success (task07, task08) runs stepped with early stop |
| a scene option the simulator declares, such as `--sim-split`, `--sim-layout-id`, `--sim-style-id` | the launch's scene |
| any other `--sim-KEY` | the launch, as option `KEY` |

Several values of a key run every combination, each as its own job named after the values (`NAME-seed-20`).
By default each episode runs in stepped mode with the manifest's seeds and
`environment`. Configurations share the same simulator image. The verifier saves
the requested options in `protocol.json` under `sim` and the effective episodes
under `episode_specs`. Launch and verification use the configuration returned by
`setup()`. Independent evaluation groups episodes by resolved configuration.
HandsOn keeps each run separate and labels it with the requested configuration.
When a run overrides the RoboDojo seed, the result records the actual layout
file and hash Kinex-Sim loaded.


## Runtime extensions

A config may add `extension: {adapter: "module:Class", options: {...}}` beside the manifest's fields. The adapter
is a class installed in the host environment and, through its wheel, in the owner and agent images. It adds
model devices to a family's episodes; the protocol, seeds, step limits and grading stay as they are.
[Programmable Sys 1](../tasks/task07/README.md#programmable-sys-1) is such an extension.

```sh
kinex-eval prepare task07 --config CONFIG.yaml --variant NAME --extension-wheel WHEEL
kinex-eval run generated/task07-NAME --instructions native -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

An extension needs an isolated `--variant` and its wheel; ordinary jobs take neither. Run the variant by its
directory: a family's name stands for its ordinary tasks.

| Hook | Called | Use |
|---|---|---|
| `prepare_images(directory, *, deployment, agent_image, wheel, kinex, tag, labels)` | by `prepare`, after the task and agent images | Build images that add the wheel; return `deployment` (a deployment file naming the new owner image) and `agent_image` |
| `configure_task(compose)` | at task generation | Adjust the generated Compose services, such as the agent container's GPU and read-only mounts |
| `configure_public(public, *, domain_id)` | for each episode, after Kinex-Sim's setup and before its DDS permissions are signed | Export device profiles into the episode's public workspace |

Like every other stage, the extension's images are built from the wheel as it is at each `prepare`.
`prepared.json` records the extension, the wheel and its SHA-256; each task's `tests/protocol.json` and the
owner's `coordinator.json` carry the extension. `kinex-eval generate` refuses a config whose extension differs
from the prepared one.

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

The Kinex session starts once every device the workspace starts loaded is ready, a model device included, so
the agent's first program finds their operations; a device that cannot start fails the session, not the task.

Spectator views are recorded at 10 Hz with 720-pixel height. Kinex-Sim holds a stepped
world until the recorder has every frame and ends each recording with the final state;
this changes wall time, not native simulation time or step limits. Kinex-Eval validates
finalized video metadata and decoding; these are live recordings, not replay
evidence. CPU tests, task generation and synthetic ROS checks do not establish
native simulator boot or task success; validate prepared images separately.

RoboCasa task01 uses `independent-evaluation-v1`: each configured seed becomes
a separate single-episode Harbor task. Its initialized native language replaces
the catalog preview before the first model call, followed by the shared episode
paragraph. Episodes use Kinex-Sim's default rig, `basic`: absolute joint targets
for the arm and torso, grip targets, base velocity and RGB-D cameras. The manifest
supplies the RoboCasa365 leaderboard's pretraining scene split and seeds 1000–1049, Kinex-Sim's catalog the
per-task horizon; the verifier checks the recorded split, kitchen IDs and 20 Hz control clock. See
[task01](../tasks/task01/README.md) and [task04](../tasks/task04/README.md).

### Scenes that change on the way

Kinex-Sim's RoboTwin scenes can change once while the robot works (`--event`, see its
[RoboTwin guide](https://github.com/stacx-lab/kinex-sim/blob/programmable-sys1/docs/robotwin.md#changes-on-the-way)): the episode then has more
steps, and the event decides its success and its end. Three fields of a family's `environment` state this:

| Field | Meaning |
|---|---|
| `scene: {event: KIND}` | The change. A family without it leaves the choice to its runs: `--sim-event KIND` |
| `extra_steps` | The steps that Kinex-Sim adds to the catalog's limit. A run whose episode has another limit stops before the first model call |
| `supplement` | One paragraph after the goal, the same for reviewed goals and native instructions |

Each verified result carries `event`, what changed, when and how long the task took afterwards, and
`native_success`, the simulator's own check. The agent is told of neither.

### Closed-book families

A family that sets `environment.closed_book` evaluates what the agent does with the robot and its model, not what
it can look up: a public simulator's task sources hold each success check and a scripted solution. Such an
episode's Compose network is internal. Its one route out is a proxy on the host's `kinex-eval-egress` network
(made on first use) that tunnels to the hosts of the run's model endpoint alone (`KINEX_EVAL_EGRESS_HOSTS`, set by
`kinex-eval run` from `-m`/`-e` or an HTTPS API base URL) and refuses every other request; the simulator has no
route out either. A run is refused when its endpoint's hosts are unknown or its base URL is plain HTTP. The Kinex
session follows the proxy and goes without Kinex's bundled web tools (`web_search`, `url_context`), which search
through the provider itself. `tests/protocol.json` and each session's `effective-model.json` and request log record
`closed_book`.
