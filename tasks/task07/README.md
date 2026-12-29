# Task 07: RoboTwin Hard

The 50 [task03](../task03/README.md) RoboTwin tasks under upstream's
domain-randomized `demo_randomized` configuration: cluttered table, random
backgrounds, lighting and table height. These are the tasks and seeds of task03's
Hard plan; this family also lets each run choose its instructions, announces the stop
on success and is closed-book. Episodes run on kinex-sim's
`robotwin/...-aloha-agilex-hard` catalog entries with the same Aloha-AgileX rig,
absolute joint control at 25 Hz. Each step limit is kinex-sim's catalog `max_steps` for the Hard
entry: task03's `step_lim` at the demonstrations' 0.06 s row period, upstream's allowance of one demonstrated row
per policy action (**600–2,550 control steps** of 0.04 s, 1.5 × task03's).

The [manifest](manifest.yaml) uses one episode, seed 0 for every task, stepped
execution and an eight-hour wall limit. Seed k is upstream evaluation's k-th
screened Hard scene, from kinex-sim's `seeds-demo_randomized.json`; the described initialization names its
native seed. The table holds each task's
first ten screened seeds, and kinex-sim refuses a seed past it until the table is extended
(`tools/robotwin_seeds.py --task-config demo_randomized --count N`).

## Instructions

Each run chooses the agent's instruction with `kinex-eval run --instructions`;
there is no default (`instruction_source: launch`):

- `catalog`: the reviewed [catalog](catalog/) goals, those of task03's Hard plan.
  Eight of them name the scene's randomized objects; for `scan_object`,
  `put_object_cabinet`, `adjust_bottle`, `place_a2b_left`, `place_a2b_right`,
  `place_object_basket`, `place_object_scale` and `place_object_stand` the manifest's
  `instruction_bindings` fill the object descriptions and `adjust_bottle`'s side from
  the public `context` kinex-sim states for the initialized episode.
- `native`: the instruction upstream's evaluation draws for the episode from its
  `unseen` pool.

Both resolve before the first model call; `instruction.json` keeps the choice, the
instruction and its bindings with the episode evidence, and each verified result
names its `instructions`. The same seeds give identical scenes under either choice.
Either choice is given in Kinex-Eval's minimal episode prompt, as every family's: the
instruction and one paragraph on time and the final response. The family sets
`environment.announce_stop_on_success`: that paragraph also says that the stepped simulation
advances only while the agent awaits a goal or a wait, and that the episode ends by itself
when the success check passes, so a final response while it still runs is a failure (as it
is under native stop-on-success).

The family is [closed-book](../../docs/kinex-sim.md#closed-book-families)
(`environment.closed_book`): upstream's task sources, with each success check and scripted
solution, and its object metadata are public, so the agent reaches its model provider alone
and has no web tools.

```sh
kinex-sim prepare robotwin --project ../kinex-sim  # also prepares the Hard background textures
make sim-robotwin                                  # shared with task03
make task07
kinex-eval run task07 --instructions native -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

kinex-eval verifies the requested seed, terminal budget, control period and native
completion, as for task03.

## Programmable Sys 1

[Programmable Sys 1](https://github.com/stacx-lab/kinex-sys1) joins the episodes through a
[runtime extension](../../docs/kinex-sim.md#runtime-extensions), as the model device `sys1`
beside the robot's own devices. Copy the manifest to `.local/task07-sys1.yaml` and add the
`extension` that kinex-sys1 documents: its adapter is `kinex_sys1.integrations.kinex_eval:Integration`,
and its options are the device, the model image and the read-only mounts of the weights.
Install kinex-sys1's wheel in this environment as well, since preparation loads the adapter:

```sh
uv pip install --no-deps WHEEL
kinex-eval prepare task07 --config .local/task07-sys1.yaml --variant sys1 --extension-wheel WHEEL
kinex-eval run generated/task07-sys1 --instructions native -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

Tasks, seeds, step limits, prompt and verdicts stay this family's. The episodes stay
closed-book: the device runs in the agent's container and needs no network.
