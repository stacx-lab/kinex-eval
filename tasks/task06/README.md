# RoboDojo with OpenRUA settings

This family evaluates Kinex through the existing kinex-eval / kinex-sim pipeline
using the published [OpenRUA simulation protocol](https://arxiv.org/html/2611.01560v2#S3.SS1).
It is a protocol adaptation, not a historical reproduction of the OpenRUA harness.
task04 retains its existing settings.

## Evaluation

- 42 base tasks, 3 seeds and 2 layouts per seed: 252 episodes per model configuration.
- Seeds 0, 1, 2 drive offline sampling without replacement from native saved layouts.
  Generalization samples one standard and one native `_random` layout per seed;
  other dimensions sample two layouts per seed. Each task/variant has a local
  Python `random.Random`, seeded with the SHA-256 integer of compact JSON
  `["seeded-native-layouts-v1", task_id, variant, sampling_seed]`. Seeds run in
  ascending order, drawing by `randrange` and removing each selected entry.
  Pools retain native numeric filename order. All six task/variant/layout
  identities are distinct. Different native IDs can contain identical scene
  bytes; file hashes expose those duplicates without changing the native pool.
  The native asset bank remains evaluation seed 0;
  sampling seeds do not configure the LLM or introduce extra physics noise.
- Preparation freezes `layout-manifest.json` with task, variant, sampling seed,
  layout ID, filename and SHA-256. Subset selection and concurrency do not change
  assignments. The owner checks loaded layout identity and bytes before model use.
- The default rig exposes an arm move goal and gripper grasp and release goals on both sides.
- Zero-shot evaluation: 252 independent single-episode Harbor trials. Every
  episode and session rerun starts with fresh containers, a fresh Kinex session
  and workspace, without previous-result feedback or cross-episode artifacts.
- Three hours of agent wall time per episode, excluding simulator initialization
  and final evidence export. Kinex stops at the three-hour deadline; Harbor
  allows another 60 seconds only for shutdown and usage export. A normal budget
  stop remains an evaluated outcome. No additional model-turn or token cap.
- Native task budgets: 200–1,900 actions. Physics runs at 250 Hz, control at
  25 Hz, ten physical substeps per action. A one-second simulation wait uses
  25 actions; model calls and tool invocations are separate counters.
- Native early termination, and the native final check (ending conditions such
  as both arms back at their initial poses) when the agent ends an episode before
  its step limit, as upstream makes it at the limit. Wait replies say why an
  episode ended; the agent can no longer act once it has. Seed-0 runs withheld
  that reason; no outcome depends on it.
- The agent receives the initialized layout's native `instruction`, a blank line,
  and its native `detailed_instruction`, including the published scoring criteria.
  Both come from the same observation manager. This preserves native object and
  color bindings for the selected layout. The [task06 prompt template](../../src/kinex_eval/task_harness/templates/robodojo-native-instruction.md)
  adds timing, feedback and completion guidance, episode boundaries and access restrictions. Verifier
  data and live verdicts stay with the owner.

`manifest.yaml` records the dimension mapping, budgets and source revisions.
Budgets were extracted from RoboDojo at
`ee67a1468510da7624a089164402359f2afc72c8`. All 54 base/variant budgets match
the original rosbridge native pin, `cb2a37d58dbbeb2777b0c2b30e97ecb8ab91095c`,
and the updated pin, `c3af1ac6ad7302c0c09d17f4b050fd3a5c68c921`.
The five dimensions contain 12/8/8/6/8 tasks (Generalization/Precision/Long-Horizon/Memory/Open).

## Preparation and execution

Prepare RoboDojo assets and rebuild the simulator after installing the companion
kinex-sim changes. Existing images do not acquire new native variants or runtime
options from source edits alone.

```sh
kinex-sim prepare robodojo
kinex-eval prepare-sim task06
kinex-eval prepare task06
kinex-eval list task06
kinex-eval run task06 -a kinex -m openai/MODEL -e openai/api \
  --agent-config .local/openrua-agent.json --reasoning-effort high \
  --device cuda:0 --dry-run
```

Choose the model and effort for the campaign explicitly. The agent config must
include a frozen `pricing` object. Prices are **USD per million tokens**; populate
actual provider rates before running, not placeholder or historical paper prices:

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

Supply this object under `pricing` in a JSON agent config. Thresholds apply to
each request's inclusive input count; the higher tier applies strictly above
its threshold. Convert non-USD rates explicitly and document conversion in the
price source/config. This implementation does not select time-of-day rates.
task06 selects SSE; the existing raw auditor currently supports OpenAI Responses
and OpenAI Codex Responses. Other provider protocols require an auditor extension.

### Library configurations

`kinex-eval generate task06 --prepared .local/prepared/task06/prepared.json --sim-config v12` writes
`generated/task06-v12`: the same 252 episodes and layouts on kinex-sim's `v12`, the `basic` rig (joint and grip
targets on topics, no move, grasp or release goals) with library version V12 in the workspace. The prompt is
the same for every configuration. It uses the prepared images. See
[kinex-sim configurations](../../docs/kinex-sim.md#kinex-sim-configurations).

## Results and accounting

`kinex-eval summarize JOBS` writes per-episode evidence and an `openrua` section in
`summary.json`: task SR/Score, dimension means and their unweighted five-dimension
mean. SR is a percentage; Score is on 0–100. Missing or duplicated episodes leave
the relevant aggregate unavailable. A normally closed wall-time budget stop
counts as an evaluated attempt. Abnormal interruptions, hard timeouts or incomplete
usage/cost records require a fresh session on the same seed/layout.

Each agent directory retains `session.jsonl`, `provider-requests.jsonl`,
`effective-model.json`, `usage-audit.json` and `cost-audit.json`. Formal accounting includes only successful requests in accepted sessions, including
successful recovery requests and recorded compaction calls. Failed HTTP/stream
requests are excluded even if the provider returned usage for them. Input is inclusive of fresh/cache-read/
cache-write tokens; reasoning is already included in output. The cost audit
records per-request charges, the full price table and hash, coverage, and excluded
request IDs. Raw logs retain discarded sessions for diagnosis. Formal task totals
require complete token breakdowns and costs for all six episodes; incomplete
tasks have no resource aggregate or lower-bound substitute.
Costs are API-equivalent estimates, not subscription charges or invoices.
Normal unsuccessful task outcomes count in both scores and resource totals.
Discarded sessions contribute neither scores nor resource totals. The runner
automatically reruns incomplete sessions up to three times in new job directories,
preserving original evidence. If recovery is exhausted, it returns nonzero with
a pending list; the campaign remains incomplete until those episodes are rerun.
Unrecovered HTTP 401/403 stops retries and new GPU assignments until authentication
is restored. GPU runs share an episode queue; `--jobs N` runs N trials at once on each GPU (default one).
Summarize the campaign jobs directory to include accepted replacement sessions.
Harbor's destructive built-in retry cleanup is disabled.

## Differences and validation limits

Kinex retains its own tools, controller, system instructions, visual context
management and compaction. Saved layouts are sampled and frozen explicitly here;
OpenRUA's historical episode manifest is not reproduced. Each episode and recovery attempt gets new containers; the shared prepared
images supply only the fixed initial tools and environment.

The native task pin is `c3af1ac6ad7302c0c09d17f4b050fd3a5c68c921`.
It includes upstream articulation-reset, pour-trigger, equation-pairing and
Mahjong fixes and updated screw/button instructions. kinex-sim pins dataset
assets at `1127bda94f172d757386945af3eb3a6754d1a4e6`. The simulator image
and the owner's `native_source` receipt record the evaluated implementation.

Earlier task06 runs used OpenRUA instruction supplements and an `organize_table`
wording override. The current protocol uses RoboDojo's own short and detailed
instructions for all 42 tasks and their scheduled variants. Keep the instruction
protocol and simulator revision with results when comparing runs. For example,
`sweep_blocks` asks the agent to sweep the blocks and `sweep_blocks_random`
asks it to sweep the objects. The two variants share a detailed instruction.

Frequency and budget alignment were checked offline against the pinned native
sources; task06 does not add startup frequency or native-budget assertions.
CPU tests cover independent generation, instruction selection, finalization,
feedback privacy, session recovery, aggregation and cost accounting. They do not establish native
Isaac execution, asset initialization or task success.
