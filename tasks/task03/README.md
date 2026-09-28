# Task 03: RoboTwin bimanual manipulation

Six native tasks use **Aloha-AgileX**, the `demo_clean` scene configuration and
absolute joint devices at 25 Hz. This is an RLE practice-control protocol, not
the official policy action space or an official difficulty ranking.

| BenchMend task | Native task | Structural challenge | Instruction source |
|---|---|---|---|
| 08 | `handover_block` | Transfer the block and place it upright on the blue pad | Final revision, unchanged |
| 28 | `place_dual_shoes` | Place both shoes flat with the specified direction and front/back assignment | Final generic-shoe revision, unchanged |
| 46 | `stack_bowls_three` | Stack three bowls and release them | Concise clarification of the original goal |
| 09 | `handover_mic` | Transfer the microphone and keep it raised on the receiving side | Concise clarification of the final revision |
| 06 | `dump_bin_bigbin` | Pour all balls into the large bin and keep the small bin raised | New correction of the disposal destination |
| 41 | `scan_object` | Hold both objects and aim the scanner close to the tea box's bottom center | New clarification of the visible alignment target |

Version 0.4.0 selects tasks whose complete published results remain below 70%
after replacing matching original episodes with their final revisions in the
[BenchMend gallery](https://benchmend-gallery.static.hf.space/gallery/robotwin/index.html).
The reviewed results are 6/10, 5/10, 6/10, 2/10, 1/10 and 2/10 in catalog order. These combine
unchanged originals and selected revisions; they are not fresh evaluations of
one instruction template. The shoe result includes one timeout. New bowl,
microphone, bin and scanner wording has not been evaluated, and external results do not establish
performance under the RLE protocol. Native predicates are unchanged. The bowl
checker uses positional and height conditions without an explicit support-contact
check; this selection retains that native limitation. The bin checker checks
ball heights without horizontal containment; this known limitation is retained.
BenchMend's bin revision requests tabletop disposal, so its failures do not
establish difficulty under the corrected large-bin instruction. Scanner wording
targets the bottom center identified by the tea-box assets and native task.

Three-bowl stacking receives 12,000 frames; the other tasks receive 10,000.
See the [budget rationale](../../docs/task-budgets.md).

`manifest.yaml` specifies three learning episodes (seeds 0, 1, 2), 10,000–12,000 native
control intervals per episode and a 28,800-second wall-clock guard. Every episode
starts a fresh world and conversation. Tools, skills and memos persist only within
one subtask. Episode one is zero-shot; subsequent episodes are learning trials.
There is one attempt per episode and no infrastructure retry. Initialization uses
the exact requested seed, with substitution and same-seed construction retries
disabled. The existing native expert prepass is retained for initialization;
it is not an agent demonstration and must not be described as no-expert setup.

Native success stops and freezes the world. The private verifier checks task,
embodiment, effective seed, state hash, final budget and the owner journal.
Invalid evidence aborts later episodes; valid native failure scores zero.

From the repository root:

```sh
rlebench list task03
make sim-robotwin
make task03
```

These commands prepare images and Harbor packages, not model evaluations.
The image recipe acquires RoboEnv's pinned clean assets. Generated packages live
in ignored `generated/task03/`. Review tools and selection receipts stay local.
Private evidence retains native initial/final states, commands, source identity
and journals. The bundled `roboenv_runtime.adapters.native_replay` command can
render native cameras at a configurable resolution during fresh-process command
replay (`--video-dir`, `--height`, `--stride`, `--cameras`). It verifies initial/final
state, control targets, budget and verdict; the record does not contain an original
per-frame trajectory for comparison. Replay reports and camera/video checks accompany
the derived MP4s. Keep full recordings and rendering output on selected artifact
storage; lightweight publication includes edited videos and check reports.
Rebuild the simulator image for runtime changes. Source/CPU tests do not establish
image-build, GPU rendering or task success.
