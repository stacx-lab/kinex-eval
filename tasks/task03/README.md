# Task 03: RoboTwin

All 50 tasks in the pinned RoboTwin `env_cfg/eval/all_tasks.yml` use the
Aloha-AgileX rig, `demo_clean`, and absolute joint control at 25 Hz. The
[catalog](catalog/) preserves stable task IDs and directory positions.

Goals include reviewed [BenchMend instructions](https://benchmend-gallery.static.hf.space/gallery/robotwin/index.html?version=revision)
and native-predicate clarifications, declared in `instruction_overrides`.
Scene-specific appearances, colors and arm assignments use the current public
context rather than assignments sampled in another episode.

`adjust_bottle`, `place_a2b_left`, and `place_a2b_right` opt into
`protocol.instruction_bindings`. Their catalog goals are templates: after native
initialization, the owner fills them from public object descriptions and arm/side
assignments. All supported adapters receive the complete goal before their first
model call. Missing bindings stop initialization. The template, bindings, and
resolved instruction are retained in owner evidence as `instruction.json`.
Static catalog goals use the same path without substitution; native wording
never replaces or extends the catalog goal.

For `dump_bin_bigbin`, the large bin is below the tabletop; the reviewed goal
retains the high lift and pouring destination supported by the native scene.
Its predicate checks object heights only. Other predicates also have incomplete
checks of intermediate shaking/stamping actions, stable release or containment;
reviewed language does not extend those native verifiers.

The [manifest](manifest.yaml) uses one episode, default seed 0 with four
explicit task seed overrides, stepped execution and an eight-hour wall limit.
Per-task limits use the official integers directly:
400–1,700 current RoboEnv frames at 25 Hz, without a conversion factor.
RoboEnv execution and counting remain unchanged; matching the integer limits
does not equate its fixed-duration frames with native policy actions. Seed substitution
is disabled; the native expert prepass remains initialization, not an agent
demonstration or measured task success. See [native budgets](../../docs/task-budgets.md).

```sh
make sim-robotwin
make task03
rlebench list task03
rlebench run task03 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

RLE verifies initialization identity, state hash, owner journal, terminal budget
and native completion. Partial native reward remains separate from binary
success. Recording and source/CPU validation follow the shared
[architecture](../../docs/architecture.md).
