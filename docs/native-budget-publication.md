# Native control budget result destination

Results using benchmark version **`0.10.3-native-steps`** belong to a separate
Hugging Face publication:

| Resource | Intended destination | Current status |
|---|---|---|
| Space | **Kinex Benchmark (Native Control Budget)** | Not created; owner and repository ID to be set at run/publication time |
| Dataset | Dedicated result/evidence Dataset paired with that Space | Not created; owner and repository ID to be set at run/publication time |

Create these resources only when the user requests their creation for an actual
run or publication. The display title above is not a repository ID. Do not infer
an owner or slug, create resources as part of preparing these task definitions,
or publish these results into the existing `RLE-Bench/kinex-benchmark` Dataset
or its existing Spaces.

When the destinations are established, record the exact Space and Dataset IDs
in the run/publication receipt and explicitly select them in the publication
workflow. The new Space should read its result rows and evidence from the new
Dataset. Preserve prior benchmark publications and historical raw results.

Retain the effective source commit, task manifest/version, task selection,
seed/instance selectors, generated protocols, image/runtime identities, and
per-task integer budget with the run. Carry native verdicts, evidence links,
original recording manifests/videos, agent sessions, and usage into the paired
Dataset; report missing evidence, usage, or recording loss explicitly.

Label RoboCasa's three estimated horizons, RoboTwin's fixed conversion, and
RoboDojo's 72-second benchmark override as
documented in [native control budgets](task-budgets.md). The default selection
is 154 tasks; the 12 RoboDojo random variants, BEHAVIOR and RoboBallet are
excluded from the default selection. A result
using another selection or budget needs its own effective protocol record.
Historical 300/600-second results must not be relabeled as this version.

This document defines the destination and provenance requirements. It does not
create a Space or Dataset, configure credentials, or run a publication.
