# Fixed evaluation seeds

LIBERO, RoboTwin and RoboDojo use the following fixed seeds for each environment
provider. These cover all 132 tasks per provider, with one episode per task.
Seed selection depends on the task and provider, not the agent or model.

| Simulator | Tasks per provider | RoboEnv family | RoboBridge family | Seeds |
|---|---:|---|---|---|
| LIBERO | 40 | [task02](../tasks/task02/manifest.yaml) | [task08](../tasks/task08/manifest.yaml) | 0 for every task |
| RoboTwin | 50 | [task03](../tasks/task03/manifest.yaml) | [task09](../tasks/task09/manifest.yaml) | 0 except the table below |
| RoboDojo | 42 | [task04](../tasks/task04/manifest.yaml) | [task10](../tasks/task10/manifest.yaml) | 0 for every task |

The manifests' `protocol.seeds` and `protocol.task_seeds` define the effective
seeds; each catalog YAML records the same value. Task generation writes these
values into the private episode configuration and verifier protocol. Runs use
these seeds directly, without a seed search or automatic substitution. LIBERO's
initial-state index remains 0 for every task.

## RoboTwin exceptions

Positions refer to the numbered catalog directories. Full task IDs have the form
`robotwin/NAME-aloha-agilex`. All tasks absent from this table use seed 0 in both
providers.

| Position | Name | RoboEnv seed | RoboBridge seed |
|---|---|---:|---:|
| 04 | scan-object | 5 | 5 |
| 05 | stack-bowls-three | 12 | 12 |
| 08 | put-object-cabinet | 0 | 37 |
| 10 | lift-pot | 1 | 1 |
| 12 | beat-block-hammer | 1 | 1 |
| 14 | click-alarmclock | 1 | 1 |
| 16 | dump-bin-bigbin | 5 | 5 |
| 25 | pick-diverse-bottles | 1 | 1 |
| 27 | place-a2b-left | 16 | 16 |
| 28 | place-a2b-right | 8 | 8 |
| 30 | place-bread-skillet | 0 | 1 |
| 36 | place-fan | 1 | 1 |
| 38 | place-object-basket | 0 | 2 |
| 39 | place-object-scale | 2 | 2 |
| 43 | press-stapler | 1 | 1 |
| 45 | shake-bottle | 4 | 4 |
| 46 | shake-bottle-horizontally | 2 | 2 |
| 48 | stack-bowls-two | 6 | 6 |

RoboEnv has 15 nonzero overrides; RoboBridge has 18. The three provider differences
are `put-object-cabinet`, `place-bread-skillet` and `place-object-basket`.

These three pairs use different initialization settings and should be reported as
such when comparing providers. The manifest and catalog values are authoritative
for new task generation; prepared tasks retain the seeds recorded at preparation.

## Published reference

The [reference evaluation](https://huggingface.co/spaces/RLE-Bench/kinex-benchmark-native-budget-with-robobridge)
uses these seeds for `kinex-astra` with RoboEnv and `codex-astra` with RoboBridge.
Its [pinned episode index](https://huggingface.co/datasets/RLE-Bench/kinex-benchmark-native-budget-with-robobridge/resolve/8bcacbd5a53fc966f7a8e674d00fac7b43c45ccb/data.json)
records the effective configuration and evidence links for each selected episode,
including measured failures.
