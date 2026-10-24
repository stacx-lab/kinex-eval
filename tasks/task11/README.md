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

The exact instructions and complete layouts are in `catalog/`. They select the
single `t2-household` factory with `backend_kwargs.task_spec.version: 5`.
RoboEnv owns the physical assets, shared room geometry, input validation,
contact measurements and verifier. This family owns task selection, language
and evaluation protocol. Version 5 uses the complete pinned SIMPLE/HSSD house 102344022, including its
original architecture, furniture, materials and lighting style. Task stations
are remapped onto the actual dining table, kitchen island, sideboard and office
desk. Instructions and semantic goals remain unchanged; coordinates and routes
are versioned. The activity table is a task alias of the original dining table.
The old office chair and closed office door leaf are removed for access; task 19
replaces one static sideboard with the functional drawer cabinet and removes two
decorations outside the new cabinet top. The door task excludes one source wall
ornament that intersects its panel. Six original rugs are named floor supports.
A purpose-built
open bookcase, two unscaled HSSD consoles, cart docking rails and a doorway in the
existing entrance corridor supply task-specific fixtures. These additions are
explicit adaptations, not claims about the source house's original floor plan.

GraspNet supplies the tomato soup can, bowl, apple and cracker box at their
calibrated physical dimensions. Native task mechanisms retain their named joints,
contact regions and open cavities, with rounded manufactured edges, continuous
vessel rims and a continuous mug handle. These mechanisms are authored, not
scanned SIMPLE articulated models. Verifier surfaces bind to actual USD furniture
nodes; desk, bay and doorway checks use the new scene geometry. Versions 3 and 4
retain their historical scene definitions for frozen-source replay.

The `0.5.0-realtime` protocol specifies seeds 0, 1 and 2: 20 tasks and 60 episodes.
Each episode has a 3,600-second wall-clock deadline, native stop-on-success and
recording. Physics continues during reasoning and tool calls, without a frame
cap. `stepped.yaml` selects `0.5.0-stepped`: idle physics freezes, with 18,000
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
