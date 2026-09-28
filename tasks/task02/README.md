# Task 02: LIBERO Curated

Five curated subtasks from `libero_spatial`, `libero_goal` and `libero_10`, each a three-episode
learning sequence. Each episode starts a fresh world and conversation. Tools,
skills and memos persist within a subtask; different subtasks use separate
workspaces. Control uses RoboEnv joint devices, so results are not directly
comparable to official LIBERO OSC evaluations.

## Tasks and protocol

Native task IDs are zero-based with `task_order_index=0`.

| Subtask | Native suite / ID | Instruction |
|---|---|---|
| 01-bowl-from-top-drawer | `libero_spatial` / 4 | pick up the black bowl in the top drawer of the wooden cabinet and place it in the center of the plate |
| 02-bowl-in-top-drawer | `libero_goal` / 3 | open the top drawer and put the bowl inside |
| 03-mug-in-microwave | `libero_10` / 9 | put the yellow and white mug in the microwave and close it |
| 04-bowl-in-drawer | `libero_10` / 3 | put the black bowl in the bottom drawer of the cabinet and close it |
| 05-plate-in-front-of-stove | `libero_goal` / 5 | push the plate to the front of the stove, close to its front edge |

Version 0.6.0 selects tasks that remain below 10/10 native successes in the
[BenchMend LIBERO results](https://benchmend-gallery.static.hf.space/gallery/libero/index.html).
Spatial 04 and Goal 05 use the final published revision instructions; the other
three use the gallery's original instructions. Catalog order is
`[libero/spatial_4, libero/goal_3, libero/10_9, libero/10_3, libero/goal_5]`.
The retained microwave and bottom-drawer tasks keep their existing paths.
Goal 05 retains its native stove-front region and the audited final wording;
its failed runs include a documented wrong-fixture completion claim, not proof
that every failure is a control error. See the [instruction audit](https://tianqi-zh.github.io/robot-agent-gallery/LIBERO_ALIGNMENT.md).
Native predicates are unchanged. BenchMend's control interface and 500-step
budget differ from this RLE protocol, so its results do not establish RLE
success rates. Historical runs retain their original definitions and instructions.

[manifest.yaml](manifest.yaml) defines the default protocol:

| Setting | Default |
|---|---|
| Episodes / seeds / official state indices | 3 / `[0, 1, 2]` / `[0, 1, 2]` |
| Physics clock | Synchronous, 20 Hz control |
| Native action horizon | 5,000 frames, including five initialization frames |
| Agent wall time per episode | 28,800 seconds |
| Attempts / infrastructure retries | 1 / 0 |
| Model-loop cap | None |
| Reward | Successful valid episodes divided by 3 |

The budget allows 250 seconds at 20 Hz; see [budget rationale](../../docs/task-budgets.md).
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
