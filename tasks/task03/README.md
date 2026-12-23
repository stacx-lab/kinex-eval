# Task 03: RoboTwin

All 50 tasks in the pinned RoboTwin `env_cfg/eval/all_tasks.yml` use the
Aloha-AgileX rig and absolute joint control at 25 Hz, under one of two plans:

| Plan | Upstream configuration | Kinex-Sim tasks | Control steps |
|---|---|---|---:|
| [Clean](manifest.yaml), the default | `demo_clean` | `robotwin/NAME-aloha-agilex` | 400–1,700 |
| [Hard](hard.yaml) | `demo_randomized`: cluttered table, random backgrounds, lighting and table height | `robotwin/NAME-aloha-agilex-hard` | 600–2,550 |

The [catalog](catalog/) holds both definitions of each task, `NN-NAME` and
`NN-NAME-hard`, and preserves stable task IDs and directory positions. Each plan
selects its own 50.

Goals include reviewed [BenchMend instructions](https://benchmend-gallery.static.hf.space/gallery/robotwin/index.html?version=revision)
and native-predicate clarifications, declared in `instruction_overrides`.
Scene-specific appearances, colors and arm assignments come from the public
`context` Kinex-Sim states for the initialized episode.

For `adjust_bottle`, `place_a2b_left`, and `place_a2b_right`, the task instruction
includes object descriptions and arm assignments from the initialized scene.
Hard's goals also name the object of `scan_object` (and its scanner),
`put_object_cabinet`, `place_object_basket`, `place_object_scale` and
`place_object_stand`, to tell it from the cluttered table's other objects.
The agent receives the resolved goal before its first model call. The goal
and its public context are retained in `instruction.json` with the episode evidence.

For `dump_bin_bigbin`, the large bin is below the tabletop; the reviewed goal
retains the high lift and pouring destination supported by the native scene.
Its predicate checks object heights only. Other predicates also have incomplete
checks of intermediate shaking/stamping actions, stable release or containment;
reviewed language does not extend those native verifiers.

Both plans use one episode at seed 0, stepped execution and an eight-hour wall
limit. Seed k is the k-th scene upstream's evaluation runs for the task: Kinex-Sim's
seed tables list, per configuration, the native seeds that pass upstream's expert
check, and the described initialization names the native seed in use. See
[fixed evaluation seeds](../../docs/task-seeds.md) for the complete seed policy.
Step limits are Kinex-Sim's catalog limits: Clean tasks have **400–1,700 control
steps at 25 Hz**, the upstream per-task limits with Kinex-Sim's ten-substep control
steps, and Hard tasks **600–2,550**. Each control step has a fixed
duration; native policy actions can span a different duration. The native expert
prepass is initialization, outside the agent's
control budget and measured result. See [control budgets](../../docs/task-budgets.md).

```sh
make sim-robotwin
make task03
kinex-eval list task03
kinex-eval run task03 -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

Choose Hard at preparation, as a variant beside the Clean tasks or, without
`--variant`, in their place:

```sh
make task03 ARGS="--config tasks/task03/hard.yaml --variant hard"
kinex-eval run generated/task03-hard -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

If needed, prepare assets once with `kinex-sim prepare robotwin --project ../kinex-sim`;
Hard's randomized backgrounds are part of it. The simulator image is shared by
both plans. Kinex-Eval verifies the requested
seed, terminal budget, control period and native completion. Partial native reward
remains separate from binary success. See [execution and evidence](../../docs/architecture.md) for recordings and
verification details.
