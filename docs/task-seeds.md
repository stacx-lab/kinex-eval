# Fixed evaluation seeds

Each family uses fixed seeds with one episode per task. Seed selection depends on
the task, not the agent or model.

| Family | Tasks | Seeds |
|---|---:|---|
| [task01](../tasks/task01/manifest.yaml) | 50 | 0 except the 15 tasks below |
| [task02](../tasks/task02/manifest.yaml) | 50 | 0 except 22 per-task overrides in the manifest |
| [task03](../tasks/task03/manifest.yaml) | 400 | 0 except 120 per-entry overrides in the manifest |

The manifests' `protocol.seeds` and `protocol.task_seeds` define the effective
seeds; each catalog YAML records the same value. Task generation writes these
values into the private episode configuration and verifier protocol. Runs use
these seeds directly, without a seed search or automatic substitution.

## task01 exceptions

Positions refer to the numbered catalog directories. Full task IDs have the form
`robotwin/NAME-aloha-agilex`. All tasks absent from this table use seed 0.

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

The manifest and catalog values are authoritative for new task generation;
prepared tasks retain the seeds recorded at preparation.
