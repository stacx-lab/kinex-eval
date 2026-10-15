# Task 05: BEHAVIOR

Ten activities use R1Pro with physical grasping. The catalog covers the native
definitions below; it does not rank activities by measured difficulty.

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
instance 0, stepped execution, native stop-on-success and an eight-hour agent wall
limit. Task-specific budgets use the official evaluator's
`int(1.5 * mean_human_episode_length)` formula: 5,867–39,090 control steps at
30 Hz. The instance index is separate from the random seed. See
[control budgets](../../docs/task-budgets.md) for the source statistics and limits.

Catalog instructions clarify containment, distribution, final object states and
attachment while preserving native BDDL predicates. Preparation validates task,
scene and robot identity; the verifier checks the restored instance and state
hash, physical grasping, owner journal and native verdict.
Initialization requires the complete scene, including all support floors from
the selected native template. Native startup has a 1,800-second deadline and the
container health check allows 2,100 seconds. These limits are separate from the
agent wall limit and control-step budget.

```sh
make sim-behavior
make task05
rlebench list task05
rlebench run task05 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

Simulator preparation requires explicit license acceptance. RoboEnv owns
spectator recording; recording availability and evidence validity are reported
separately from task success.
