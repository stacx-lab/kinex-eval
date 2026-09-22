# Task 02: LIBERO Long

Five curated subtasks from native suite `libero_10`, each a three-episode
learning sequence. Each episode starts a fresh world and conversation. Tools,
skills and memos persist within a subtask; different subtasks use separate
workspaces. Control uses RoboEnv joint devices, so results are not directly
comparable to official LIBERO OSC evaluations.

## Tasks and protocol

Native task IDs are zero-based with `task_order_index=0`.

| Subtask | Native ID | Goal |
|---|---:|---|
| 01-book-in-caddy | 5 | Book in the caddy's back compartment |
| 02-mug-and-pudding | 6 | White mug on plate, pudding to its right |
| 03-mug-in-microwave | 9 | Yellow/white mug in microwave, close it |
| 04-bowl-in-drawer | 3 | Black bowl in bottom drawer, close it |
| 05-soup-and-sauce-in-basket | 0 | Alphabet soup and tomato sauce in basket |

Selection uses the three failures and two slowest successes in the
[September 16 pilot](https://stacx-lab.github.io/libero_long-eval-assets/).
A single attempt per task does not establish a general difficulty ranking.
The authored catalog defines membership; historical results are not agent inputs.

[manifest.yaml](manifest.yaml) defines the default protocol:

| Setting | Default |
|---|---|
| Episodes / seeds / official state indices | 3 / `[0, 1, 2]` / `[0, 1, 2]` |
| Physics clock | Synchronous, 20 Hz control |
| Native action horizon | 20,000 frames, including five initialization frames |
| Agent wall time per episode | 28,800 seconds |
| Attempts / infrastructure retries | 1 / 0 |
| Model-loop cap | None |
| Reward | Successful valid episodes divided by 3 |

The budget allows 1,000 seconds at 20 Hz; see [budget rationale](../../docs/task-budgets.md).
The family uses the shared `rlebench2.native_tasks` generator and episode lifecycle.

The verifier checks the owner verdict, action journal and native initialization
identity (suite, task, state index, seed, controller and asset hashes). Missing
or invalid evidence stops the sequence. Native success predicates are unchanged.
Report native outcomes and execution interruptions separately. Episode-order
curves describe learning sequences with changing initial states, not independent
zero-shot replicates.

`prepare --config PATH` or `generate --config PATH` accepts an explicit protocol
override, including `environment.max_steps: null` for unlimited native steps.
Feedback or workspace reset requires `protocol.version: episodic-learning-v2`
and a benchmark version different from `0.2.0`. Its optional
`previous_episode_feedback: true` exposes only the previous owner-verified
result; `memory_retention: reset` archives and clears the generated workspace
between episodes. Defaults retain resources without explicit previous-result
feedback.

## Prepare and run

Preparation records the selected Kinex version and source identity without
pinning the task family to a release number. Populated `third_party/` sources
are reused. Rebuild task images after source changes; existing deployments
retain their original code and protocol. Validate compatibility when changing
the selected Kinex revision.

```sh
rlebench list task02
make sim-libero
make task02
rlebench run task02 -a kinex -m openai/MODEL \
  --reasoning-effort low --service-tier default --device cuda:0 --dry-run
```

The simulator build prepares RoboEnv's pinned LIBERO source and official assets.
Task generation reuses that image and writes ignored Harbor packages under
`generated/task02/`. Use `task02/<subtask>` to select one task, or `-a codex` to
run the same protocol with Codex. See [agent options](../../docs/agents.md).

The owner retains full private state and camera recordings. Shared
`rlebench2.recording` checks recording integrity and snapshots learned resources;
these artifacts do not change rewards. Agent cameras remain at the catalog's
native resolution. GPU playback and paid-model evaluation are separate checks.
