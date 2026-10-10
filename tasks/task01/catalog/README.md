# Task 01 catalog

The ten native RoboCasa tasks below use the Panda–Omron rig. Instructions are
reviewed against native episode language and completion predicates. Sampled
objects and fixture assignments come from `roboenv describe`; explicitly
reviewed goals govern completion. Native predicates remain unchanged.

| Definition | Native task |
|---|---|
| [01-load-condiments-in-fridge](01-load-condiments-in-fridge/task.yaml) | `LoadCondimentsInFridge` |
| [02-filter-microwavable-item](02-filter-microwavable-item/task.yaml) | `FilterMicrowavableItem` |
| [03-store-dumplings](03-store-dumplings/task.yaml) | `StoreDumplings` |
| [04-divide-buffet-trays](04-divide-buffet-trays/task.yaml) | `DivideBuffetTrays` |
| [05-make-cheesecake-filling](05-make-cheesecake-filling/task.yaml) | `MakeCheesecakeFilling` |
| [06-multistep-steaming](06-multistep-steaming/task.yaml) | `MultistepSteaming` |
| [07-scale-portioning](07-scale-portioning/task.yaml) | `ScalePortioning` |
| [08-scrub-cutting-board](08-scrub-cutting-board/task.yaml) | `ScrubCuttingBoard` |
| [09-prepare-veggie-dip](09-prepare-veggie-dip/task.yaml) | `PrepareVeggieDip` |
| [10-prepare-vegetable-roasting](10-prepare-vegetable-roasting/task.yaml) | `PrepareVegetableRoasting` |

The last two entries add multi-stage appliance use and washing followed by
placement. Selection reflects source-level structure, not a measured ranking.
Preparation checks native identity and explicit instruction-override selection before
creating task packages. [Protocol and budgets](../README.md) apply to every entry.
