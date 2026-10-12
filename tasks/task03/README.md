# Task 03: RoboTwin

All 50 tasks in the pinned RoboTwin `env_cfg/eval/all_tasks.yml` use the
Aloha-AgileX rig, `demo_clean`, and absolute joint control at 25 Hz. The existing
ten task definitions, IDs and directory positions are unchanged:

| Order | Native task | Selection context |
|---|---|---|
| 01 | `handover_block` | Retained; bimanual transfer |
| 02 | `place_dual_shoes` | Retained; paired orientation and placement |
| 03 | `put_bottles_dustbin` | Retained; multiple-object disposal |
| 04 | `scan_object` | Retained; alignment of two held objects |
| 05 | `stack_bowls_three` | Three-object stacking |
| 06 | `stack_blocks_three` | Ordered three-block tower |
| 07 | `hanging_mug` | Reorientation, regrasping and hanging |
| 08 | `put_object_cabinet` | Coordinated drawer access and placement |
| 09 | `blocks_ranking_size` | Size ordering and multiple placements |
| 10 | `lift_pot` | Coordinated bimanual grasp and upright lifting |

The remaining 40 tasks are appended in native registry order at positions 11–50.
They use the matching
[BenchMend revisions](https://benchmend-gallery.static.hf.space/gallery/robotwin/index.html?version=revision)
where available, otherwise the
[Gallery original goals](https://benchmend-gallery.static.hf.space/gallery/robotwin/index.html?version=original).
Sampled appearances, mat colors and arm assignments from other episodes are
generalized to the current scene. Small clarifications cover native placement
alignment, orientation, lift height, gripper release and lid support. All additions
are listed in `instruction_overrides`; `roboenv describe` provides current scene
details while the reviewed goal governs completion.

`adjust_bottle`, `place_a2b_left`, and `place_a2b_right` opt into
`protocol.instruction_bindings`. Their catalog goals are templates: after native
initialization, the owner fills them from public object descriptions and arm/side
assignments. All supported adapters receive the complete goal before their first
model call. Missing bindings stop initialization. The template, bindings, and
resolved instruction are retained in owner evidence as `instruction.json`.
Static catalog goals use the same path without substitution; native wording
never replaces or extends the catalog goal.

For `dump_bin_bigbin`, the Gallery revision's tabletop destination conflicts
with the pinned predicate: the small bin must remain above 1 m and all balls
must settle at heights of 0.13–0.25 m, below the 0.74 m table. Its instruction
therefore retains the high lift and directs pouring into the floor-mounted large
bin, matching the native scene and expert. The predicate itself only checks
heights. Native predicates remain unchanged, including their incomplete checks
of shaking and stamping history, stable release and containment. Instructions
clarify the required terminal state without establishing that every intended
intermediate action is verified.

The [manifest](manifest.yaml) uses one episode, seed 0, stepped execution and an
eight-hour wall limit. Per-task limits are five times the official policy-action
horizons: 2,000–8,500 current RoboEnv frames at 25 Hz. This fixed conversion is a
permissive approximation for the different accounting units, not an exact
native-policy equivalence. RoboEnv counting remains unchanged. Seed substitution
is disabled; the native expert prepass remains initialization, not an agent
demonstration or measured task success. See [native budgets](../../docs/task-budgets.md).

```sh
make sim-robotwin
make task03
rlebench list task03
rlebench run task03 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

RLE verifies initialization identity, state hash, owner journal, terminal budget
and native completion. Partial native reward is retained separately from binary
success. RoboEnv spectator MP4s and their manifest are archived with the private
evidence; recording errors do not rewrite native scores. CPU/source checks do
not establish GPU startup or task success.
