# Task 05: BEHAVIOR

This family is temporarily paused in the default benchmark (`selection: []`).
Its catalog and native protocol are retained. To resume, use an alternate
manifest with an explicit selection or pass task IDs to `rlebench prepare --ids`.
The commands below apply after opting back in.

Ten activities use R1Pro with physical grasping. The eight support-branch
activities are retained; spraying and attachment add particle coverage and
mechanical connection goals. Their selection is based on native definitions,
not measured v0.10 success or difficulty.

| Order | Native activity |
|---|---|
| 01 | `assembling_gift_baskets` |
| 02 | `can_meat` |
| 03 | `moving_boxes_to_storage` |
| 04 | `clean_up_your_desk` |
| 05 | `setting_the_fire` |
| 06 | `clean_a_trumpet` |
| 07 | `slicing_vegetables` |
| 08 | `freeze_pies` |
| 09 | `spraying_for_bugs` |
| 10 | `attach_a_camera_to_a_tripod` |

The [manifest](manifest.yaml) uses one seed-0 episode and released training
instance 0, stepped execution, native stop-on-success and a 28,800-second wall
limit. Task-specific budgets use the official evaluator's
`int(1.5 * mean_human_episode_length)` formula: 5,867–39,090 action frames at
30 Hz. The instance index is separate from the random seed. See
[native budgets](../../docs/task-budgets.md) for the frozen statistics and limits.

Reviewed instructions make small clarifications to containment, distribution,
final object states and attachment. They preserve native BDDL predicates and
avoid adding numeric thresholds or action recipes. Preparation validates task,
scene and robot identity; the verifier checks the restored instance and state
hash, physical grasping, owner journal and native verdict.
Before agent startup, initialization also requires RoboEnv's full-scene loading
receipt: all support floors from the selected native template must be loaded
and present in the sealed initial state, with no room filter.
Complete scenes have a 1,800-second native startup deadline and a 2,100-second
container health-check allowance for concurrent cold starts. These initialization
limits are separate from the agent wall limit and native action-frame budget.

```sh
make sim-behavior
make task05
rlebench list task05
rlebench run task05 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

Simulator preparation uses existing explicit license acceptance. Native
initialization and GPU evaluation are separate from catalog/source checks.
RoboEnv owns spectator recording; recording availability and evidence validity
are reported separately from task success.
