# Task 03: RoboTwin bimanual manipulation

Five native tasks use **Aloha-AgileX**, the `demo_clean` scene configuration and
absolute joint devices at 25 Hz. This is an RLE practice-control protocol, not
the official policy action space or an official difficulty ranking.

| Native task | Structural challenge |
|---|---|
| `open_microwave` | Grasp a handle and follow the door hinge |
| `stack_blocks_three` | Stack red, green and blue in order and release both grippers |
| `lift_pot` | Hold both side handles and lift the pot upright with two arms |
| `put_object_cabinet` | Open the drawer with one arm while holding and placing the object with the other |
| `put_bottles_dustbin` | Put three bottles in the side bin, transferring between arms as needed |

Version 0.2.0 selects visible fixture and object goals after reviewing the pinned
implementations and [official task demonstrations](https://robotwin-platform.github.io/doc/tasks/).
It replaces hanging mug, stacking bowls and microphone handover. Public instructions
specify the final release or hold conditions. Native predicates are unchanged;
expert demonstrations do not establish success with the current device harness.

Microwave opening receives 15,000 frames, bottle disposal 17,000, block stacking
12,000, and the other tasks 10,000. See the [budget rationale](../../docs/task-budgets.md).

`manifest.yaml` specifies three learning episodes (seeds 0, 1, 2), 10,000–17,000 native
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
