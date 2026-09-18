# Task 01 catalog

These checked-in RoboEnv task YAMLs are the authoritative task list for RLE-Bench
Task 01, version 0.1.0. The starting set follows `SUBTASKS` in the public repo's
`../RLE-Bench/tasks/task01/harness/config.py`, in the same order:

| Definition | Task ID | Goal |
|---|---|---|
| [01-open-fridge](01-open-fridge/task.yaml) | `robocasa/OpenFridge` | Open the fridge door |
| [02-close-cabinet](02-close-cabinet/task.yaml) | `robocasa/CloseCabinet` | Close the cabinet door |
| [03-turn-on-stove](03-turn-on-stove/task.yaml) | `robocasa/TurnOnStove` | Turn on the stove burner |
| [04-pick-place-counter-to-drawer](04-pick-place-counter-to-drawer/task.yaml) | `robocasa/PickPlaceCounterToDrawer` | Move the target object into the drawer |
| [05-pick-place-microwave-to-counter](05-pick-place-microwave-to-counter/task.yaml) | `robocasa/PickPlaceMicrowaveToCounter` | Move the target object onto the counter |

Only the task selection is carried over. This project's episode protocol and
shared public device information apply to every harness; the public repo's
L1/L2/L3 variants are not separate tasks here.

Each YAML defines a native task, robot, instruction, and backend parameters.
All five reference the public robot `robocasa/robocasa-panda-omron`. Native device
bindings are supplied by RoboEnv’s installed package; no camera selectors or
deployment paths belong in these task definitions.
Preparation validates availability against the image's discovered native tasks
and snapshots these files. Discovery never changes this list or replaces the
authored configuration. The per-episode seed, clock, step cap, and success-stop
policy come from the family manifest when generating the final launch YAMLs.
RoboEnv receives those YAMLs directly when starting each simulation service.

To extend the benchmark, add another numbered directory containing `task.yaml`,
review its instruction and native success condition, and update the family version
when publishing a changed benchmark. `selection: all` means all YAMLs here;
`--ids` selects a subset. Native availability checks do not certify solvability.
