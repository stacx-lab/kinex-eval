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

Regenerate previously prepared task files to apply these defaults, using
`make task03-assets` and `make task09-assets` with existing compatible prepared
images, or `rlebench prepare task03` and `rlebench prepare task09` for fresh
preparation. Existing generated tasks and historical results retain their own
seed values.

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

We aimed to use the same seed for each task wherever both RoboEnv and RoboBridge
could initialize successfully. For each of these three tasks, we searched 50 seeds
but did not find a seed that allowed both environments to initialize successfully.
These tasks therefore retain different seeds for each provider, matching the
published evaluation settings; those pairs are not same-seed trials.

## Published reference

These values match all 264 final selected episodes in the
[Native Budget with RoboBridge Space](https://huggingface.co/spaces/RLE-Bench/kinex-benchmark-native-budget-with-robobridge)
as published on 2026-10-15: `kinex-astra` uses RoboEnv and `codex-astra` uses
RoboBridge. The reference includes measured failures as well as successes;
superseded attempts are excluded.

- [Space source index](https://huggingface.co/spaces/RLE-Bench/kinex-benchmark-native-budget-with-robobridge/blob/7352230aa7bdd569d7213a221373289986657073/data-source.json)
  pins Dataset revision `8bcacbd5a53fc966f7a8e674d00fac7b43c45ccb`.
- [Dataset episode index](https://huggingface.co/datasets/RLE-Bench/kinex-benchmark-native-budget-with-robobridge/resolve/8bcacbd5a53fc966f7a8e674d00fac7b43c45ccb/data.json)
  has SHA-256 `a4d14c8687a5cd97b9babf02d0aca24e08b50e301493b1de90a4bbca0e41bdd6`.
- Each selected episode's seed agrees with its measured protocol, provenance and
  linked immutable verifier protocol. All 264 linked verifier results are valid;
  RoboEnv initialization receipts report the same requested and effective seeds
  wherever those fields are present.
