# Fixed evaluation seeds

Each protocol fixes seeds or an ordered selection rule independent of the model.

| Simulator | Tasks | Family | Seeds | Native initialization |
|---|---:|---|---|---|
| RoboCasa | 50 | [task01](../tasks/task01/manifest.yaml) | 1000–1049, separate sessions | Pretraining kitchens, objects and placements from the seed |
| LIBERO | 40 | [task02](../tasks/task02/manifest.yaml) | 0 for every task | Official initial state 0 |
| RoboTwin | 50 | [task03](../tasks/task03/manifest.yaml), Clean or [Hard](../tasks/task03/hard.yaml) | 0 for every task | Upstream evaluation's first screened scene under the plan's configuration |
| RoboDojo | 42 | [task04](../tasks/task04/manifest.yaml) | Evaluation seed 0, 50 layouts, separate sessions | Upstream's evaluation set of saved layouts |
| BEHAVIOR | 10 | [task05](../tasks/task05/manifest.yaml) | 0 for every task | Public test instance `301 + seed % 20` |
| HandsOn | 66 | [task06](../tasks/task06/README.md) | Candidates 0–19 for zero-shot | First ten accepted resets per task, each at the task-specific public seed |
| RoboTwin Hard | 50 | [task07](../tasks/task07/manifest.yaml) | 0 for every task | As task03's Hard plan |
| RoboTwin 2.0-Plus | 400 | [task08](../tasks/task08/manifest.yaml) | 0 for every task | Upstream Plus evaluation's first screened scene under the task's configuration |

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

## RoboTwin

Upstream's evaluation tries a task's native seeds in order and runs a seed only once its expert check
passes. Kinex-Sim screens those seeds into a table per configuration (`demo_clean` for the Clean plan,
`demo_randomized` for Hard), and seed k launches the k-th of them. The owner checks that the described
`initialization` names a native seed, and each result records it. Both plans run seed 0 for every task, so
no task needs a seed of its own; a seed past Kinex-Sim's table is refused at launch.

Prepared tasks retain the seeds recorded at preparation.
