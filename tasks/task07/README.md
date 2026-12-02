# Task 07: RoboTwin Hard

The 50 [task03](../task03/README.md) RoboTwin tasks under upstream's
domain-randomized `demo_randomized` configuration: cluttered table, random
backgrounds, lighting and table height. Episodes run on kinex-sim's
`robotwin/...-aloha-agilex-hard` catalog entries with the same Aloha-AgileX rig,
absolute joint control at 25 Hz and task03's per-task step limits (**400–1,700
control steps**, kinex-sim's catalog `max_steps`).

The [manifest](manifest.yaml) uses one episode, seed 0 for every task, stepped
execution and an eight-hour wall limit. Seed k is upstream evaluation's k-th
screened Hard scene, from kinex-sim's `seeds-demo_randomized.json`; the described
initialization names its native seed. kinex-sim refuses a Hard launch until that
table is screened (`tools/robotwin_seeds.py --task-config demo_randomized`).

## Instructions

Each run chooses the agent's instruction with `kinex-eval run --instructions`;
there is no default (`instruction_source: launch`):

- `catalog`: the [catalog](catalog/) goals reviewed for the earlier rosbridge Hard
  family. Eight of them name the scene's randomized objects; for `scan_object`,
  `put_object_cabinet`, `adjust_bottle`, `place_a2b_left`, `place_a2b_right`,
  `place_object_basket`, `place_object_scale` and `place_object_stand` the manifest's
  `instruction_bindings` fill the object descriptions and `adjust_bottle`'s side from
  the public `context` kinex-sim states for the initialized episode.
- `native`: the instruction upstream's evaluation draws for the episode from its
  `unseen` pool.

Both resolve before the first model call; `instruction.json` keeps the choice, the
instruction and its bindings with the episode evidence, and each verified result
names its `instructions`. The same seeds give identical scenes under either choice.

```sh
kinex-sim prepare robotwin          # also prepares the Hard background textures
make sim-robotwin                   # shared with task03
make task07
kinex-eval run task07 --instructions native -a kinex -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

kinex-eval verifies the requested seed, terminal budget, control period and native
completion, as for task03. A [runtime extension](../../docs/kinex-sim.md#runtime-extensions)
can add model devices such as programVLA's to every episode.
These Hard scenes come from kinex-sim's screened seed table, so results are not
paired with earlier rosbridge Hard runs, which used native seeds directly.
