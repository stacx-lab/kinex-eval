# Fixed evaluation seeds

Each family uses fixed seeds. RoboCasa has five independent episodes per task;
the other standard families have one. Seed selection depends on the task, not
the agent or model.

| Simulator | Tasks | Family | Seeds | Native initialization |
|---|---:|---|---|---|
| RoboCasa | 50 | [task01](../tasks/task01/manifest.yaml) | 0–4, separate sessions | Pretrain kitchens, objects and placements from the seed |
| LIBERO | 40 | [task02](../tasks/task02/manifest.yaml) | 0 for every task | Official initial state 0 |
| RoboTwin | 50 | [task03](../tasks/task03/manifest.yaml) | 0 for every task | Upstream evaluation's screened `demo_clean` scene |
| RoboDojo | 42 | [task04](../tasks/task04/manifest.yaml) | 0 for every task | Saved layout `ids[seed % len(ids)]` |
| BEHAVIOR | 10 | [task05](../tasks/task05/manifest.yaml) | 0 for every task | Public test instance `301 + seed % 20` |
| RoboTwin Hard | 50 | [task07](../tasks/task07/manifest.yaml) | 0 for every task | Upstream evaluation's screened `demo_randomized` scene |
| RoboTwin Plus | 400 | [task08](../tasks/task08/manifest.yaml) | 0 for every task | Upstream Plus evaluation's screened scene for the configuration |

The separate [task06 RoboDojo protocol](../tasks/task06/README.md#evaluation)
draws two saved layouts per sampling seed (0, 1, 2) from the native evaluation
seed-0 bank. The owner passes the selected layout index to kinex-sim and checks
the loaded filename and SHA-256 against the frozen layout manifest.

The manifests' `protocol.seeds` and `protocol.task_seeds` define the effective
seeds. Task generation writes them into the private episode configuration and
verifier protocol. Runs use these seeds directly, without a seed search or
automatic substitution; an initialization failure is reported at its seed.

RoboCasa creates a fresh native environment, agent container, conversation and
workspace for each task/seed pair. The seeds reproduce this harness's sampling;
they are not a claim to reproduce the official evaluator's 50-scenario sequence.

Prepared tasks retain the seeds recorded at preparation.
