# Task 03: RoboTwin bimanual manipulation

Five native tasks use **Aloha-AgileX**, the `demo_clean` scene configuration and
absolute joint devices at 25 Hz. This is an RLE practice-control protocol, not
the official policy action space or an official difficulty ranking.

| Native task | Structural zero-shot challenge |
|---|---|
| `hanging_mug` | Regrasp and transfer between arms, then align the mug handle with a rack |
| `stack_blocks_three` | Two successive stable placements; native vertical tolerance is 12 mm |
| `stack_bowls_three` | Repeated stacking with curved contacts and both grippers released |
| `put_object_cabinet` | Coordinate an articulated cabinet with object insertion |
| `handover_mic` | Transfer a slender object; native checks require the receiving grip and releasing hand |

Selection follows the pinned task implementations and [official task documentation](https://robotwin-platform.github.io/doc/tasks/hanging_mug.html).
The hanging-mug page reports 63% expert data-generation success for Aloha and 0%
for Piper; these are **not zero-shot model scores**. Aloha avoids selecting Piper's
known generation difficulty as a model failure. No model evaluation informed this
selection, and no new native solvability claim is made.

The stacking tasks receive 12,000 frames; other tasks receive 10,000. See
[budget rationale](../../docs/task-budgets.md) for the upstream references and margin.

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
