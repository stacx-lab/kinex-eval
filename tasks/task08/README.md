# Task 08: RoboTwin Plus

The 50 [task03](../task03/README.md) RoboTwin tasks under each of RoboTwin
2.0-Plus's eight evaluation configurations: clean, vision noise, lighting, camera,
robot state, background, objects and language, 400 tasks on kinex-sim's
`robotwin-plus/...-aloha-agilex-CONFIG` catalog. Each keeps task03's rig, absolute
joint control at 25 Hz and per-task step limits (**400–1,700 control steps**,
kinex-sim's catalog `max_steps`, upstream Plus's `_eval_step_limit.yml`). Camera
images carry the configuration's perturbations.

The [manifest](manifest.yaml) uses one episode, seed 0 for every task, stepped
execution and an eight-hour wall limit. Seed k is upstream Plus evaluation's k-th
screened scene under the task's configuration, from kinex-sim's
`simulators/robotwin-plus/seeds-CONFIG.json` (`environment.screened_seeds`); kinex-sim refuses
a launch until that configuration's table is screened, and its
[RoboTwin 2.0-Plus page](https://github.com/stacx-lab/kinex-sim/blob/programmable-sys1/docs/robotwin-plus.md#seeds)
lists the tables it ships.

## Instructions

Each run chooses with `kinex-eval run --instructions`, as for
[task07](../task07/README.md):

- `catalog`: the goals reviewed for the earlier rosbridge Plus family
  (`plus-rle-instructions-v2`), with the same scene bindings as task07's. Under
  `demo_language_plus` they replace the R1/R2/R3 robustness wording, so that
  condition then measures the other perturbations under normalized language.
- `native`: upstream Plus's instruction for the episode, from the `seen`
  descriptions or, under `demo_language_plus`, from the R1/R2/R3 pools.

Either choice is given in Kinex-Eval's minimal episode prompt, as task07's, with the
same announcement of the stepped clock and the stop on success (0.19.0). Like task07, the
family is [closed-book](../../docs/kinex-sim.md#closed-book-families) (0.20.0).

```sh
kinex-sim prepare robotwin-plus
make sim-robotwin-plus
make task08
kinex-eval run task08 --instructions native --ids robotwin-plus/handover-block-aloha-agilex-light \
  -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```
