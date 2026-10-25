# Task 11: Booster T2 household manipulation

Twenty version-5 tasks use RoboEnv's Isaac Lab backend and Booster T2 with Revo2
hands in a connected, furnished living/dining room, kitchen and entry. These are
custom benchmark tasks, not official LIBERO, RoboTwin or SIMPLE results.

| Slot | Task | Physical interaction |
| --- | --- | --- |
| 01 | Insert shape blocks | Fit a cylinder and cube through distinct open apertures |
| 02 | Touch blocks in order | Left-hand blue contact and withdrawal, then right-hand red contact and withdrawal |
| 03 | Balance the scale | Add or remove physical weights until released equilibrium |
| 04 | Put the can in the bowl | Pick up, contain and release while the bowl stays on the table |
| 05 | Hang the mug | Engage its open handle with a load-bearing hook |
| 06 | Scrape blocks into the pan | Sweep both blocks with a held blade and return the tool |
| 07 | Carry the bowl level | Walk from the kitchen island to the sideboard plate |
| 08 | Pull and park the cart | Steer around furniture into a physical parking bay |
| 09 | Deliver two objects | Carry the apple to the plate and the can to the tray, in either order |
| 10 | Slide the can | Maintain support while moving onto the round mat |
| 11 | Light the reading book | Operate the switch and aim a real lamp at the pages |
| 12 | Turn the box | Turn the standing box on its mat to face the plate |
| 13 | Stack the cans | Release the tomato can on the upright beans can |
| 14 | Open the jar with both hands | Hold the jar off the counter while removing its lift-off lid |
| 15 | Open the trash lid | Make the hinged bin opening accessible |
| 16 | Pound the pegs | Use mallet-head taps to drive both pegs flush, then return the tool |
| 17 | Push the chair | Tuck the upright chair under the reading desk |
| 18 | Fetch the book | Retrieve it from the bookcase and deliver it to the desk tray |
| 19 | Store the remote | Open the drawer, put the remote inside, and close it |
| 20 | Deliver the parcel through the door | Open the door first and carry the parcel through with both hands |

The exact instructions and layouts are in [catalog/](catalog/). Tasks use the
`t2-household` factory with `backend_kwargs.task_spec.version: 5`. RoboEnv owns
simulation and native verification; this family owns instructions, selection
and evaluation protocol.

## Prepare and run

Prepare the robot/controller and scene assets using
[RoboEnv's Booster T2 guide](https://github.com/stacx-lab/RoboEnv/blob/main/docs/booster-t2.md),
and accept the Isaac Sim terms before building:

```sh
rlebench list task11
rlebench prepare-sim task11 --roboenv ../RoboEnv
rlebench prepare task11 --variant t2-realtime --roboenv ../RoboEnv --kinex ../kinex
```

Run the prepared directory printed by `prepare` using the
[standard run command](../../README.md#run). For stepped evaluation, use a
separate variant and pass `--config tasks/task11/stepped.yaml` to `prepare`.
Rebuild the simulator image after changing native code or assets; editing a
host checkout does not update an existing image.

## Protocol

The `0.5.0-realtime` protocol specifies seeds 0, 1 and 2: 20 tasks and 60 episodes.
Each episode has a 3,600-second wall-clock deadline, native stop-on-success and
recording. Physics continues during reasoning and tool calls, without a frame
cap. `stepped.yaml` selects `0.5.0-stepped`: idle physics freezes, with 18,000
control frames (360 simulated seconds at 50 Hz) and the same wall deadline.
The 100 standing initialization frames are excluded. Seeds vary the robot's
initial pose slightly; they do not constitute three independently randomized
rooms or a robustness study. Report modes and versions separately.

## Scene and success conditions

The scene uses the furnished SIMPLE/HSSD house 102344022 and calibrated GraspNet
scans for the tomato soup can, bowl, apple and cracker box. Task fixtures and
mechanisms are authored additions; selected source furniture is removed or
replaced for access. Scanned visuals use calibrated collision approximations.
The suite is an adapted house, and not all objects are scanned assets.

Placement refers to physical plates, trays, bowls or mats. Centering is relative
to the receiver, and support comes from native contacts. Pickup requires hand
support without scene support. Final placements must be released and settled.
Instructions also specify requirements such as order, sliding, level carrying,
both hands or a named tool; a final pose alone cannot satisfy those goals.

## Results and recording

Required recording views are `third_person`, `head` and `hand`, with videos on a
shared simulation timeline. Missing a required view makes the recording
incomplete even if the native task succeeded. Spectator images do not add agent
observations. Native verdict, replay, media, usage and agent completion remain
separate reported facts.

Retain each episode's resolved YAML under `environment/sim/`, source and asset
identities, and simulator image with the results. Replay uses the original
frozen source and task definition. Report task versions, execution modes and
seed coverage explicitly; a single-seed run covers 20 of the default 60 episodes.
