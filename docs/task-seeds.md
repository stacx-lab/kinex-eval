# Fixed evaluation seeds

Each family uses fixed seeds. RoboCasa has 50 independent episodes per task and
RoboDojo two, one per sampled layout; the other families have one. Seed selection
depends on the task, not the model.

| Simulator | Tasks | Family | Seeds | Native initialization |
|---|---:|---|---|---|
| RoboCasa | 50 | [task01](../tasks/task01/manifest.yaml) | 1000–1049, separate sessions | Pretraining kitchens, objects and placements from the seed |
| LIBERO | 40 | [task02](../tasks/task02/manifest.yaml) | 0 for every task | Official initial state 0 |
| RoboTwin | 50 | [task03](../tasks/task03/manifest.yaml) | 0 except the table below | `setup_demo` for the seed |
| RoboDojo | 42 | [task04](../tasks/task04/manifest.yaml) | Evaluation seed 0, 50 layouts, separate sessions | Upstream's evaluation set of saved layouts |
| BEHAVIOR | 10 | [task05](../tasks/task05/manifest.yaml) | 0 for every task | Public test instance `301 + seed % 20` |
| RoboTwin Hard | 50 | [task07](../tasks/task07/manifest.yaml) | 0 for every task | Upstream evaluation's screened `demo_randomized` scene |
| RoboTwin Plus | 400 | [task08](../tasks/task08/manifest.yaml) | 0 for every task | Upstream Plus evaluation's screened scene for the configuration |

The [RoboDojo protocol](../tasks/task04/README.md#episodes) runs each task's first 50
saved layouts of the native evaluation seed-0 bank, as upstream's evaluation does. The owner passes the
selected layout index to Kinex-Sim as its seed and checks the loaded filename and
SHA-256 against the frozen layout manifest.

The manifests' `protocol.seeds` and `protocol.task_seeds` define the effective
seeds. Task generation writes them into the private episode configuration and
verifier protocol. Runs use these seeds directly, without a seed search or
automatic substitution; an initialization failure is reported at its seed.

RoboCasa creates a fresh native environment, agent container, conversation and
workspace for each task/seed pair. The seeds reproduce this harness's sampling;
they are not a claim to reproduce the official evaluator's 50-scenario sequence.

## RoboTwin exceptions

Positions refer to the numbered catalog directories. Full task IDs have the form
`robotwin/NAME-aloha-agilex`.

| Position | Name | Seed |
|---|---|---:|
| 04 | scan-object | 5 |
| 05 | stack-bowls-three | 12 |
| 10 | lift-pot | 1 |
| 12 | beat-block-hammer | 1 |
| 14 | click-alarmclock | 1 |
| 16 | dump-bin-bigbin | 5 |
| 25 | pick-diverse-bottles | 1 |
| 27 | place-a2b-left | 16 |
| 28 | place-a2b-right | 8 |
| 36 | place-fan | 1 |
| 39 | place-object-scale | 2 |
| 43 | press-stapler | 1 |
| 45 | shake-bottle | 4 |
| 46 | shake-bottle-horizontally | 2 |
| 48 | stack-bowls-two | 6 |

Prepared tasks retain the seeds recorded at preparation.
