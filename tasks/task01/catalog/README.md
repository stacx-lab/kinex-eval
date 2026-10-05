# Task 01 catalog

These checked-in RoboEnv task YAMLs are the authoritative task list for RLE-Bench
Task 01. The selection covers eight composite kitchen tasks with
different planning, manipulation, appliance, timing, and contact requirements:

| Definition | Task ID | Goal |
|---|---|---|
| [01-load-condiments-in-fridge](01-load-condiments-in-fridge/task.yaml) | `robocasa/LoadCondimentsInFridge` | Put the specified condiments on the top fridge shelf, relocating existing items to other shelves as needed |
| [02-filter-microwavable-item](02-filter-microwavable-item/task.yaml) | `robocasa/FilterMicrowavableItem` | Remove the specified fruit to the plate, then microwave the bowl containing only the specified meat |
| [03-store-dumplings](03-store-dumplings/task.yaml) | `robocasa/StoreDumplings` | Place two dumplings side by side in each container and store both filled containers in the fridge |
| [04-divide-buffet-trays](04-divide-buffet-trays/task.yaml) | `robocasa/DivideBuffetTrays` | Distribute the two named food groups onto separate dining-counter trays |
| [05-make-cheesecake-filling](05-make-cheesecake-filling/task.yaml) | `robocasa/MakeCheesecakeFilling` | Put three ingredients in the mixer bowl, lower the head, and turn on the mixer |
| [06-multistep-steaming](06-multistep-steaming/task.yaml) | `robocasa/MultistepSteaming` | Rinse the specified food under running water, turn off the faucet, transfer that same item to the pot, and place the pot on the named burner |
| [07-scale-portioning](07-scale-portioning/task.yaml) | `robocasa/ScalePortioning` | Release the specified food on the scale, wait for weighing, then move it to the dining-counter plate |
| [08-scrub-cutting-board](08-scrub-cutting-board/task.yaml) | `robocasa/ScrubCuttingBoard` | Scrub across the board with the sponge, then release it and move the gripper clear |

The same episode protocol and public device information apply to every harness.
Version 0.4.0 retains DivideBuffetTrays with a shorter instruction, adds seven
composite tasks, and removes OpenFridge, SnackSorting, TurnOnStove, and
PickPlaceMicrowaveToCounter. The three-episode protocol and native success
predicates remain unchanged. Older prepared tasks retain their original selection;
prepare a new task export before evaluating this catalog.

LoadCondimentsInFridge and FilterMicrowavableItem use the scene-generated
instruction returned by `roboenv describe`. MultistepSteaming retains the sampled
food and burner while clarifying rinsing and the identity of the transferred item.
The remaining entries provide concise clarifications of their public goals.
No instruction fixes a sampled episode's food names or burner position across seeds.
Static clarifications also replace the public goal through the manifest's
`instruction_overrides`; dynamic tasks combine the catalog's completion
requirements with the scene details returned by `roboenv describe`.

Selection used the [BenchMend RoboCasa gallery](https://benchmend-gallery.static.hf.space/gallery/robocasa/index.html)
and native goal audits. Each selected task has one published original failure,
with no published revised run. Those single-episode results do not establish RLE
success rates; instruction revisions require separate evaluation.

Each YAML defines a native task, robot, instruction, and backend parameters.
All eight reference the public robot `robocasa/robocasa-panda-omron`. Native device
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
