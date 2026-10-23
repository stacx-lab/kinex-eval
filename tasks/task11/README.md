# Task 11: Booster T2 household manipulation

Twenty version-4 tasks use RoboEnv's Isaac Lab backend and Booster T2 with Revo2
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

The exact instructions and complete layouts are in `catalog/`. They select the
single `t2-household` factory with `backend_kwargs.task_spec.version: 4`.
RoboEnv owns the physical assets, shared room geometry, input validation,
contact measurements and verifier. This family owns task selection, language
and evaluation protocol. Version 4 composes pinned SIMPLE/HSSD furniture and GraspNet props in the
accepted household layout. It requires the checksum-verified SIMPLE scene depot.
The original HSSD floor plan is not used: task coordinates, routes and all 20
instructions remain unchanged. GraspNet supplies the tomato soup can, bowl, apple
and cracker box; task-specific mechanisms retain native joints and open cavities,
with HSSD diffuse materials. Asset reuse coverage is not a claim that all objects
are scanned or supplied by SIMPLE. Version 3 definitions retain their authored
room and physics for historical replay.

The `0.4.0-realtime` protocol specifies seeds 0, 1 and 2: 20 tasks and 60 episodes.
Each episode has a 3,600-second wall-clock deadline, native stop-on-success and
recording. Physics continues during reasoning and tool calls, without a frame
cap. `stepped.yaml` selects `0.4.0-stepped`: idle physics freezes, with 18,000
control frames (360 simulated seconds at 50 Hz) and the same wall deadline.
The 100 standing initialization frames are excluded. Seeds vary the robot's
initial pose slightly; they do not constitute three independently randomized
rooms or a robustness study. Report modes and versions separately.

Placement refers to physical plates, trays, bowls or mats. Centering uses the
receiver's local central region and support comes from native contacts. Brief
touches and tool impacts are evaluated at 200 Hz. Pickup requires actual hand
support without support from the scene; there is no hidden eight-centimeter
lift. Final placements must be released and settled. The public instructions
state additional process requirements such as order, sliding, carrying level,
using both hands or a named tool. A final pose alone cannot satisfy those goals.

Required recording views are `third_person`, `head` and `hand`, with videos on a
shared simulation timeline. Missing a required view makes the recording
incomplete even if the native task succeeded. Spectator images do not add agent
observations. Native verdict, replay, media, usage and agent completion remain
separate reported facts.

```sh
rlebench list task11
rlebench prepare-sim task11 --roboenv ../RoboEnv
rlebench prepare task11 --variant t2-realtime --roboenv ../RoboEnv --kinex ../kinex
```

Use the prepared directory printed by `prepare`. Pass
`--config tasks/task11/stepped.yaml` for stepped evaluation. Preparation requires
accepted Isaac Sim terms and the checksum-verified robot/controller depot in
RoboEnv's Booster T2 guide. Assets and source must be present in the effective
simulator image; changing a host checkout does not update an existing image.

Release acceptance requires native checks of every selected initialization,
physical positive and shortcut-negative examples for every verifier, public
T2-control completion evidence, camera/scene inspection, and fresh-process
replay. CPU tests, construction and no-action startup checks establish different
parts of that contract; none alone certifies solvability or release quality.
Retain the resolved task YAML, source identities and effective image with each
receipt. Historical version-2 and version-3 recordings keep their original definitions and
verdicts; this replacement does not relabel them.
