# Task 03: RoboTwin

All 50 tasks in the pinned RoboTwin `env_cfg/eval/all_tasks.yml` use the
Aloha-AgileX rig, `demo_clean`, and absolute joint control at 25 Hz. The
[catalog](catalog/) preserves stable task IDs and directory positions.

Goals include reviewed [BenchMend instructions](https://benchmend-gallery.static.hf.space/gallery/robotwin/index.html?version=revision)
and native-predicate clarifications, declared in `instruction_overrides`.
Scene-specific appearances, colors and arm assignments come from the initialized
episode's public context.

For `adjust_bottle`, `place_a2b_left`, and `place_a2b_right`, the task instruction
includes object descriptions and arm assignments from the initialized scene.
The agent receives the resolved goal before its first model call. The goal
and its public context are retained in `instruction.json` with the episode evidence.

For `dump_bin_bigbin`, the large bin is below the tabletop; the reviewed goal
retains the high lift and pouring destination supported by the native scene.
Its predicate checks object heights only. Other predicates also have incomplete
checks of intermediate shaking/stamping actions, stable release or containment;
reviewed language does not extend those native verifiers.

The [manifest](manifest.yaml) uses one episode, default seed 0 with 15
explicit task seed overrides, stepped execution and an eight-hour wall limit.
See [fixed evaluation seeds](../../docs/task-seeds.md) for the complete seed policy.
Tasks have **400–1,700 control steps at 25 Hz**, using the upstream per-task
limits with Kinex-Sim's ten-substep control steps. Each control step has a fixed
duration; native policy actions can span a different duration. Seed substitution
is disabled. The native expert prepass is initialization, outside the agent's
control budget and measured result. See [control budgets](../../docs/task-budgets.md).

```sh
make sim-robotwin
make task03
kinex-eval list task03
kinex-eval run task03 -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

If needed, prepare assets once with `kinex-sim prepare robotwin --project ../kinex-sim`. Kinex-Eval verifies the requested
seed, terminal budget, control period and native completion. Partial native reward
remains separate from binary success. See [execution and evidence](../../docs/architecture.md) for recordings and
verification details.
