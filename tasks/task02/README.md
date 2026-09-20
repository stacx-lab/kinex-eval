# Task 02: LIBERO Long

Five curated native subtasks, each a three-episode learning sequence. The same
subtask retains agent-authored tools, skills and memos; every episode gets a
fresh world and conversation. Different subtasks start separate workspaces.
This is a RoboEnv joint-device evaluation, not official LIBERO OSC evaluation.

## Selection

Native suite `libero_10` is LIBERO Long. IDs below are zero-based, using native
`task_order_index=0`. Source: the [September 16 zero-shot evaluation](https://stacx-lab.github.io/libero_long-eval-assets/).
The reproducible selection receipt is [selection.json](selection.json), including
source hashes and all ten candidate results. Historical evidence is never copied
into agent workspaces.

| Subtask | Native ID | Goal | Historical result | Time | Native frames |
|---|---|---|---|---|---|
| 01-book-in-caddy | 5 | Book in the caddy's back compartment | Failure | 12.17 min | 2,351 |
| 02-mug-and-pudding | 6 | White mug on plate, pudding to its right | Failure | 8.57 min | 1,773 |
| 03-mug-in-microwave | 9 | Yellow/white mug in microwave, close it | Failure | 19.98 min | 7,594 |
| 04-bowl-in-drawer | 3 | Black bowl in bottom drawer, close it | Success | 15.28 min | 6,585 |
| 05-soup-and-sauce-in-basket | 0 | Alphabet soup and tomato sauce in basket | Success | 8.94 min | 2,988 |

The two successful tasks rank highest by observed execution wall time; they also
rank highest by native frames. Each old task had only one attempt at initial
state 0 with Astra medium. This selects empirically demanding trajectories, not
a statistically established intrinsic difficulty ranking. The old failures are
selection evidence, not task02 results.

## Protocol

| Setting | task01 | task02 |
|---|---|---|
| Episodes per subtask | 5 | 3 |
| Seeds | 0–4 | 0–2 |
| Official fixed-state indices | Not applicable | 0–2, explicitly assigned |
| Fresh world / conversation | Each episode | Each episode |
| Retained learning | Tools, skills, memos within subtask | Same |
| Physics clock | Synchronous | Synchronous, 20 Hz control |
| Native action horizon | 5,000 | 5,000 |
| Agent wall time per episode | 28,800 seconds | 28,800 seconds |
| Additional model-loop cap | None | None |
| Native success / stop-on-success | Owner authority | Same, unchanged LIBERO predicates |
| Attempts / infrastructure retries | 1 / 0 | 1 / 0 |

Keep the lifecycle, evidence isolation, episode learning and scoring common.
Version 0.2.0 uses the requested common 5,000-frame and 8-hour budgets.
The historical 6,585-frame drawer success exceeds this cap and does not imply
success under this protocol. A seed alone does not select a new LIBERO official state. The verifier checks
the actual owner initialization (suite, task, state index, seed, controller,
initialization frames and asset hashes). Five native initialization frames count
in the step counter. No agent reset/restore/checkpoint is permitted.

The final subtask reward is successful valid episodes divided by three. Missing
or invalid owner evidence halts subsequent steps, and must be reported separately
from a valid native failure. Report the per-episode learning curve and the mean
of the five subtask rewards. These are learning sequences, not 15 independent
zero-shot replicates. Results across different budgets/simulators, or against
the old medium/single-state run, are not controlled improvement estimates.

Agent RGB cameras remain the native catalog's 256×256; changing sensor resolution
requires a separately versioned RoboEnv catalog/protocol. Full private recording
contains every post-initialization integration state, commands and two camera
streams. The owner recorder supports later 768×768 state playback with an
integrity check. Playback is not command resimulation. Native GPU replay remains
a separate validation gate.

## Preparation and future evaluation

The implementation targets **Kinex 0.4.0**, checked against the effective staged
companion before task image preparation. Receipts include the version, revision
and source-content identity; local source edits remain distinguishable from a
pristine release. Existing populated `third_party/` sources are reused, so inspect
them instead of assuming `--kinex` replaces them.

```sh
rlebench list task02
make sim-libero ARGS='--roboenv ../RoboEnv'
make task02 ARGS='--roboenv ../RoboEnv --kinex ../kinex'
```

Generated Harbor packages live under `generated/task02/` at the repository root
and are ignored by Git. The `task02` and `task02/<subtask>` run aliases resolve
there; authored definitions remain under `tasks/task02/`.

The simulator image uses RoboEnv's pinned LIBERO installer and bundled official
assets, exports all native availability and scene-specific robot catalogs, and
has no runtime host-asset mounts. Simulator builds are explicit and independent
of task generation. After actual image preparation, preview a future job:

```sh
rlebench run task02 -a kinex -m openai/gpt-6-astra \
  --agent-config tasks/task02/kinex-astra-low.json \
  --device cuda:0 --name task02-kinex-v040-astra-low --dry-run
```

This keeps Astra low and standard service tier, with no fast mode. Removing
`--dry-run` launches evaluation. The September 20 campaign evaluates native IDs
5, 6 and 9 with both harnesses, using three sequential seeds each (18 episodes).
Local campaign manifests and owner evidence, not this document, determine run status.
The shared Codex adapter can run the same generated tasks for a harness comparison;
freeze its effective effort/service settings and executable version separately.

For a later [lightweight publication like task01](https://huggingface.co/datasets/RLE-Bench/robocasa-openfridge-kinex-v0.3.0-astra-low-eval),
retain original owner recordings and full local evidence. Create a separate
public tree with sessions, interaction images, learned resources, verdicts,
protocol/source identities, verified edited videos and manifests. Exclude raw
`model.mjb`, `states.f64` and duplicate evidence archives. Run status and measured
performance must come from the campaign's owner evidence.

The review tools under `dev/` build an 18-episode comparison for native IDs 5, 6
and 9. Given a frozen campaign directory containing `campaign.json`, `jobs/`
and captured interaction assets, start continuous reporting with:

```sh
python3 tasks/task02/dev/watch.py "$CAMPAIGN_DIR"
```

The watcher updates `web/` while a separate process renders completed owner
recordings. It does not launch model evaluation. Failed render attempts retain
their evidence and write `review/*/render-error.json` for inspection. Final
videos use two native 768px views, 4x simulation speed, a one-second initial
hold and a two-second final hold. State integrity, camera alignment and decode
checks must pass before a video is linked. Serve only `web/` with HTTP byte-range
support; keep the full campaign and its native state archives private.

For a Dataset plus Static Space following the existing RoboCasa publication,
use the repository skill at
[`publish-rlebench-eval`](../../.agents/skills/publish-rlebench-eval/SKILL.md).
The task-owned `dev/publication.py` stages the completed September 20 three-task
campaign, including the quota interruption on Kinex task 9 / seed 2. It preserves
the native unsuccessful verdict while recording that execution did not finish
normally. Review code reads per-step exceptions even when the parent job exits
successfully. Publication does not rerun evaluation.

The published Kinex(v0.4.0) / Codex comparison is available as a
[Static Space](https://huggingface.co/spaces/RLE-Bench/libero-long-kinex-v0.4.0-astra-low-eval)
and a [lightweight Dataset](https://huggingface.co/datasets/RLE-Bench/libero-long-kinex-v0.4.0-astra-low-eval).
The 18 recorded attempts have native success counts 1/9 for Kinex(v0.4.0) and
3/9 for Codex, including one quota-interrupted Kinex attempt; see the execution
labels and publication report before interpreting the aggregate counts.
