# Task 03: RoboTwin bimanual manipulation

Four native tasks use **Aloha-AgileX**, the `demo_clean` scene configuration and
absolute joint devices at 25 Hz. This is an RLE practice-control protocol, not
the official policy action space or an official difficulty ranking.

| Subtask | BenchMend task | Native task | Structural challenge | Instruction source |
|---|---|---|---|---|
| 01 | 08 | `handover_block` | Transfer the block and place it upright on the blue pad | Final revision, unchanged |
| 02 | 28 | `place_dual_shoes` | Place both shoes flat with the specified direction and front/back assignment | Generic-shoe revision with release stated |
| 03 | — | `put_bottles_dustbin` | Move all three bottles into the left-side dustbin | Clarified object count and destination |
| 04 | 41 | `scan_object` | Hold both objects and aim the scanner close to the tea box's bottom center | New clarification of the visible alignment target |

The [BenchMend gallery](https://benchmend-gallery.static.hf.space/gallery/robotwin/index.html)
provides selection evidence. The reviewed external results are 6/10, 5/10,
7/10 and 2/10 in catalog order. These combine unchanged originals and
selected revisions; they are not fresh evaluations of one instruction template.
The shoe result includes one timeout. External results do not establish performance
under the RLE protocol. Native predicates are unchanged.
The bottle checker requires all three centers inside the fixed dustbin region;
it does not measure full-mesh containment or require a handover.
The scanner task is retained: facing its optical window toward the tea-box bottom
center at a 2–3 cm gap provides a natural completion state accepted by the native
predicate. Static checks cover all five scanner models. Selection requires that
correct execution of the stated goal can pass; it does not require the predicate
to reject every incomplete action. The predicate uses closed-gripper commands and
does not independently verify optical visibility or actual grasp contacts.
The authored goals also appear in `roboenv describe` through the manifest's
`instruction_overrides`. Handover predicates check the final arrangement, not
the complete transfer history. Shoe placement remains under review: the native
open-gripper check reads commanded opening, and success can freeze the world
before physical release finishes. Instruction clarification does not fix that
limitation or establish stable placement.

All four subtasks receive 20,000 frames per episode.
See the [budget rationale](../../docs/task-budgets.md).

`manifest.yaml` specifies three learning episodes (seeds 0, 1, 2), 20,000 native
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
