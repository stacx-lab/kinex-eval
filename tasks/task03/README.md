# Task 03: RoboTwin

Ten native tasks use the Aloha-AgileX rig, `demo_clean`, and absolute joint
control at 25 Hz. The four support-branch tasks are retained and six tasks add
multi-object, bimanual and orientation requirements. These are structural
selection reasons, not a measured difficulty ranking.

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

`handover_block`, `place_dual_shoes`, `scan_object` and `blocks_ranking_size`
apply the matching [BenchMend clarifications](https://benchmend-gallery.static.hf.space/gallery/robotwin/index.html?version=revision)
to the native `full_description`. Sampled object appearances from other episodes
are not imported. The other instructions are unchanged. `roboenv describe`
provides the current scene details; explicitly reviewed goals govern completion.
Native predicates remain unchanged, including their imperfect coverage of
intermediate actions, stable release and containment.

The [manifest](manifest.yaml) uses one episode, seed 0, 7,500 action frames
(300 × 25 Hz), stepped execution and an eight-hour wall limit. Seed substitution
is disabled. RoboEnv's native expert prepass remains part of initialization;
it is not an agent demonstration or measured task success. See
[native budgets](../../docs/task-budgets.md).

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
