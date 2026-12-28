# Task 04: RoboDojo

The [catalog](catalog/) contains RoboDojo's 42 simulation tasks on the dual ARX X5 rig, in its
[five dimensions](https://robodojo-benchmark.com/doc/sim-tasks/): 12 Generalization, 8 Precision,
8 Long-Horizon, 6 Memory and 8 Open tasks. The [manifest](manifest.yaml) pins protocol `robodojo-v1`
(version `0.16.0-kinex-sim`) on the RoboDojo revision Kinex-Sim prepares, which each episode records, and runs
RoboDojo's own evaluation set as its Agent Track requires: **2,100 independent episodes**. The
[Kinex Benchmark](https://huggingface.co/spaces/stacx-lab/kinex-benchmark) reports its RoboDojo results on
these episodes; each result series records the RoboDojo release it ran on. Protocols before 0.15.0 sampled two
layouts per task, 84 episodes; their results are not comparable. Protocol 0.15.0 ran the same episodes with a
longer prompt of timing, dual-arm, inspection and completion guidance.

## Episodes

- **Layouts.** RoboDojo's evaluation set as upstream's `scripts/internal/summarize_result.py` counts it, at
  native evaluation seed 0, the Agent Track's one seed: each task's first 50 saved layouts in native numeric
  order, a Generalization task's first 25 standard and first 25 native `_random` ones. Upstream skips a layout
  its support arm leaves unstable and evaluates the next; here such an episode ends without a verdict and stays
  pending.
- **Frozen assignment.** Preparation writes `layout-manifest.json` with each episode's task, variant, layout
  ID, file and SHA-256. Subsets and concurrency do not change it, and the owner checks the loaded layout's file
  and hash before the first model call.
- **Independence.** Every episode is its own Harbor trial with fresh containers, a fresh Kinex session and
  workspace, and no previous-result feedback or cross-episode artifacts.
- **Budgets.** Each task's step limit is Kinex-Sim's catalog `max_steps`, RoboDojo's native `step_lim`:
  **200–1,900 control steps at 25 Hz**, each ten 250 Hz physics substeps, so a one-second wait uses 25 steps.
  The agent has three hours of wall time per episode, excluding simulator initialization and evidence export.
  Kinex stops at the deadline and Harbor allows 60 more seconds for shutdown and usage export; a budget stop is
  an evaluated outcome. There is no model-turn or token cap.
- **Termination.** Native early termination applies. When the agent ends an episode before its step limit,
  Kinex-Sim makes RoboDojo's final check (such as both arms back at their initial poses) at once, as upstream's
  `EvalEnv.run_eval` does for a policy that returns early. Wait replies say only that the episode ended, never
  why; the agent can no longer act once it has.

## Instructions

Before the first model call the agent receives the initialized layout's native `instruction`, a blank line and
its native `detailed_instruction`, which includes RoboDojo's scoring criteria. Both come from Kinex-Sim's
description of the running episode, so object and color bindings match the layout. The shared
[episode template](../../src/kinex_eval/task_harness/templates/episode-instruction.md) adds one paragraph: `world.now()` reports the
time used and allowed, keep trying until the episode ends, and the final response ends the episode, so give it
only when public evidence supports every requirement. `harness.md` stays empty.

Catalog instructions are previews and never reach the agent: RoboDojo's native short instruction at the prepared
revision, or a neutral preview for the four tasks whose native instruction names layout-specific categories,
colors or targets (`classify-objects-by-language`, `general-pickup`, `pour-by-language`,
`stack-blocks-by-language`). Each episode records the prepared simulator's RoboDojo revision,
and the owner checks before model use that the running simulator describes the same one.

## Robot configuration

The manifest selects no configuration, so episodes run Kinex-Sim's default `basic` rig: joint targets for each
arm, grip targets for each gripper and three 640×480 RGB cameras (head and both wrists), with no shipped
library. Other Kinex-Sim configurations run the same episodes with `--sim-config`, as separate cohorts:
`hexashell` (arm motion and gripper actions with `kinex.lib.arms` and `kinex.lib.perception`),
`depth` (RGB-D cameras) and `v10` (the basic rig with a tool and skill library).
See [Kinex-Sim options](../../docs/kinex-sim.md#kinex-sim-options).

## Prepare and run

```sh
kinex-sim prepare robodojo --project ../kinex-sim  # skip if already prepared
make sim-robodojo
make task04
kinex-eval list task04
kinex-eval run task04 -m openai/MODEL -e openai/codex --agent-config .local/task04-agent.json \
  --reasoning-effort high --device cuda:0 cuda:1 --jobs 2 --dry-run
```

The agent configuration must include a frozen `pricing` object in **USD per million tokens**, with the
provider's actual rates for the run:

```text
pricing:
  model: exact resolved provider/model (openai-codex/MODEL for subscription runs)
  service_tier: default or priority, matching the run
  as_of: YYYY-MM-DD
  source: authoritative HTTPS price reference
  response_models: [exact provider response model IDs covered by these rates]
  tiers:
    - above_input_tokens: 0
      input: fresh input rate
      cache_read: cached input rate
      cache_write: cache creation rate
      output: output rate including reasoning
    - above_input_tokens: optional long-context threshold
      ...all four applicable rates...
```

Thresholds apply to each request's inclusive input count; a higher tier applies strictly above its threshold.
Convert non-USD rates explicitly in the source and configuration; time-of-day rates are not supported. Usage is Pi's own, so any
provider that Kinex's [endpoint recipes](../../docs/models.md) cover can run the family.

Device pools share one episode queue, and `--jobs N` runs N trials at once on each GPU. Incomplete sessions are
rerun automatically, up to three times, in new job directories that preserve the original evidence; Harbor's
destructive retry cleanup is disabled. If recovery is exhausted, the run returns nonzero with a pending list, and
the campaign stays incomplete until those episodes are rerun. An unrecovered HTTP 401 or 403 stops retries and
new assignments until authentication is restored.

## Results and accounting

`kinex-eval summarize JOBS` writes per-episode evidence and a `robodojo` section in `summary.json`: task SR
(percent) and Score (0–100), dimension means, their unweighted five-dimension mean and, under `agent_track`, the
Agent Track's: the mean over Generalization, Precision, Long-Horizon and Memory, without Open, so a run of the 34
other tasks completes it. Summarize the campaign's
jobs directory so that accepted reruns are included. A task is complete only with every planned episode accepted
and distinct layouts; missing or duplicated episodes leave the affected aggregates unavailable. A normal budget
stop is an evaluated attempt; abnormal interruptions, hard timeouts and incomplete usage or cost records need a
fresh session on the same seed and layout.

Each agent directory keeps `session.jsonl`, `provider-requests.jsonl`, `effective-model.json`,
`usage-audit.json` and `cost-audit.json`. Accounting counts the messages of accepted sessions that completed,
including recovery requests and compaction calls; messages that ended in an error, an abort or a length stop are
excluded even when they carry usage. Input includes fresh, cache-read and cache-write tokens, and output includes
reasoning. The cost audit records per-request charges, the price table and its hash, coverage and excluded
requests. Costs are API-equivalent estimates, not subscription charges or invoices. Unsuccessful episodes count
in both scores and resource totals; discarded sessions count in neither, though their raw logs are kept.

CPU tests cover generation, layout sampling, instruction resolution, the final check, feedback privacy, session
recovery, aggregation and cost accounting. They do not establish Isaac Sim execution, asset initialization or
task success; validate prepared images with a native run.

## Reproduce the 84 sampled layouts

For a smaller comparison, copy `tasks/task04/manifest.yaml` under `.local/`, give
the copy a distinct version, set `protocol.episodes` to 2 and set
`protocol.evaluation.layout_sampling` to `seeded-native-layouts-v1`. Keep seed 0.
Pass the copy to `prepare --config .local/pair.yaml --variant py84`. This restores
the historical layout sampler. It uses the current instructions and native step limits.
The 12 generalization tasks have one standard and one random layout each.
Each of the other 30 tasks has two different standard layouts. Reports group
these runs separately from the upstream 2,100 episodes.

On machines affected by the Isaac Sim allocation issue documented by Kinex-Sim,
set `KINEX_EVAL_RTX_MAX_ALLOCATION=3221225472` for the run. The generated Compose
file passes the value to the simulator only.
