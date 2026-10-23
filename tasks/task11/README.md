# Task 11: Booster T2 household manipulation

Twenty tasks use RoboEnv's Isaac Lab backend and the Booster T2 with Revo2 hands.
The suite covers different physical interactions and goal structures; substituting
an object does not create an additional task.

| ID | Task | Main requirement |
| --- | --- | --- |
| 01 | Reach table | Walk and maintain hand contact |
| 02 | Bimanual reach | Simultaneous contact with designated hands |
| 03 | Ordered reach | Complete one contact before starting the next |
| 04 | Walk and pick apple | Approach and lift |
| 05 | Can in bowl | Grasp, contain and release |
| 06 | Handover can | Transfer between hands without setting down |
| 07 | Carry box | Transport between furniture surfaces |
| 08 | Carry bowl level | Maintain orientation throughout transport |
| 09 | Can round trip | Complete an ordered return journey |
| 10 | Deliver two objects | Achieve two placements together |
| 11 | Slide can | Translate while maintaining table support |
| 12 | Swap table positions | Exchange occupied destinations |
| 13 | Rotate box | Turn in place without lifting |
| 14 | Stack cans | Align and release onto a stable object |
| 15 | Carry loaded bowl | Load, transport and retain the contents |
| 16 | Open trash lid | Lift and hold a hinged lid |
| 17 | Open oven | Pull a door to near-horizontal |
| 18 | Close door | Move a hinged door to its closed stop |
| 19 | Turn faucet | Rotate a constrained handle |
| 20 | Push chair | Translate a free-base articulated object |

The complete instructions and version-2 specifications are in `catalog/`.
They select RoboEnv's `t2-household` factory through `backend_kwargs.task_name`.
Native scene construction, validation and scoring belong to RoboEnv. Task
selection, instructions and evaluation protocol belong to this family. The
articulated objects use pinned SIMPLE assets; these are T2 tasks, not official
SIMPLE or Humanoid Everyday scores.

The default `0.2.0-realtime` protocol runs one fresh seed-0 episode per task,
with native stop-on-success, recording and a 3,600-second wall-clock deadline.
Physics continues during reasoning and tool calls, without a control-frame cap.
`stepped.yaml` selects `0.2.0-stepped`: idle physics freezes, with 18,000 control
frames (360 simulated seconds at 50 Hz) and the same wall deadline. The 100
standing initialization frames are excluded. Report modes and suite versions
separately. One seed does not establish robust multi-seed performance.

The recording contract requires `third_person`, `head` and `hand` views, their
videos and the shared simulation timeline. A recording missing a required view
is incomplete even if the native task succeeded. Spectator images do not add
agent observations.

```sh
rlebench list task11
rlebench prepare-sim task11 --roboenv ../RoboEnv
rlebench prepare task11 --variant t2-realtime --roboenv ../RoboEnv --kinex ../kinex
rlebench run .local/prepared/task11-t2-realtime -a kinex -m openai/gpt-6-astra --reasoning-effort high --device cuda:0
```

Use the prepared directory printed by `prepare`. Pass
`--config tasks/task11/stepped.yaml` for stepped evaluation. Simulator preparation
requires accepted Isaac Sim terms and the checksum-verified T2 depot described
in RoboEnv's Booster T2 guide. Assets are copied into the image; no locomanip
checkout or runtime mount is required.

Placement requires the complete object footprint inside the visible zone,
prior lifting, release and sustained support. Handover requires exclusive source
and destination holds without setting down. Carrying checks orientation and
contents during motion. Articulated goals use measured native joint or base
states. Thresholds and dwell times are explicit in each specification.

Owner evidence retains initialization, source/asset/controller identities,
commands and final state. Public geometry reaches Kinex through RoboEnv's
portable-resource manifest. Native verdict, replay, media, usage and agent
completion are separate reported facts. Static checks and short native probes
qualify task definitions; they are not task-solving demonstrations.
