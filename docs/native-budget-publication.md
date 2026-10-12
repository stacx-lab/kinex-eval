# Native control budget result destination

Results using benchmark version **`0.10.3-native-steps`** belong to a separate
Hugging Face publication:

| Resource | Intended destination | Current status |
|---|---|---|
| Space | [RLE-Bench/kinex-benchmark-native-control-budget](https://huggingface.co/spaces/RLE-Bench/kinex-benchmark-native-control-budget) | Established |
| Dataset | [RLE-Bench/kinex-benchmark-native-control-budget](https://huggingface.co/datasets/RLE-Bench/kinex-benchmark-native-control-budget) | Established |

Use these exact repository IDs for authorized runs and publication. Do not
publish native-control-budget results into the existing `RLE-Bench/kinex-benchmark`
Dataset or its Space. Preserve previous publications and historical raw results.

Retain the effective source commit, task manifest/version, task selection,
seed/instance selectors, generated protocols, image/runtime identities, and
per-task integer budget with the run. Carry native verdicts, evidence links,
original recording manifests/videos, agent sessions, and usage into the paired
Dataset; report missing evidence, usage, or recording loss explicitly.

Label RoboTwin's fixed conversion and the RoboCasa 300-second and
RoboDojo/SIMPLE 75-second benchmark overrides as
documented in [native control budgets](task-budgets.md). The default selection
is 154 tasks; the 12 RoboDojo random variants, BEHAVIOR and RoboBallet are
excluded from the default selection. A result
using another selection or budget needs its own effective protocol record.
Historical 300/600-second results must not be relabeled as this version.

This document defines the destination and provenance requirements. It does not
create a Space or Dataset, configure credentials, or run a publication.
