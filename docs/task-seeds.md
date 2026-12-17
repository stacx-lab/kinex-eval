# Fixed evaluation seeds

Each protocol fixes seeds or an ordered selection rule independent of the model.

| Simulator | Tasks | Family | Seeds | Native initialization |
|---|---:|---|---|---|
| RoboCasa | 50 | [task01](../tasks/task01/manifest.yaml) | 1000–1049, separate sessions | Pretraining kitchens, objects and placements from the seed |
| LIBERO | 40 | [task02](../tasks/task02/manifest.yaml) | 0 for every task | Official initial state 0 |
| RoboTwin | 50 | [task03](../tasks/task03/manifest.yaml) | 0 except the table below | `setup_demo` for the seed |
| RoboDojo | 42 | [task04](../tasks/task04/manifest.yaml) | Evaluation seed 0, 50 layouts, separate sessions | Upstream's evaluation set of saved layouts |
| BEHAVIOR | 10 | [task05](../tasks/task05/manifest.yaml) | 0 for every task | Public test instance `301 + seed % 20` |
| HandsOn | 66 | [task06](../tasks/task06/README.md) | Candidates 0–19 for zero-shot | First ten accepted resets per task, each at the task-specific public seed |

The [RoboDojo protocol](../tasks/task04/README.md#episodes) runs each task's first 50
saved layouts of the native evaluation seed-0 bank, as upstream's evaluation does. The owner passes the
selected layout index to Kinex-Sim as its seed and checks the loaded filename and
SHA-256 against the frozen layout manifest.

HandsOn passes the candidate index to Kinex-Sim. The public seed is the low 31 bits of
the first four SHA-256 digest bytes, read big-endian, of the compact JSON array
`["handson-eval-v1","public",native_task,index]`. Only a native pre-policy reset
rejection advances to another candidate for the same trial.

For fixed seeds, the manifests' `protocol.seeds` and `protocol.task_seeds` define the effective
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
