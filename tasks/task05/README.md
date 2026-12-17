# Task 05: BEHAVIOR

Ten activities use Kinex-Sim's BEHAVIOR R1Pro, configured as the official evaluator does. The catalog covers the native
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

The [manifest](manifest.yaml) uses one seed-0 episode, stepped execution, native
stop-on-success and an eight-hour agent wall limit. The seed selects public test
instance `301 + seed % 20`, as the evaluator's `load_batch` does. Task-specific
budgets are Kinex-Sim's catalog step limits: the official evaluator's
`int(1.5 * mean_human_episode_length)` timeout plus the step on which it truncates,
5,868–39,091 control steps at 30 Hz (since `0.14.0-kinex-sim`). See
[control budgets](../../docs/task-budgets.md) for the source statistics and limits.

Catalog instructions clarify containment, distribution, final object states and
attachment while preserving native BDDL predicates. Preparation checks task availability and step limits.
The verifier checks the requested seed, loaded instance,
terminal budget, control period and native verdict, and reports the evaluator's
`q_score`. Native startup has a 1,800-second deadline and the container health
check allows 2,100 seconds. These limits are separate from the
agent wall limit and control-step budget.

```sh
make sim-behavior
make task05
kinex-eval list task05
kinex-eval run task05 -m openai/MODEL -e openai/codex --device cuda:0 --dry-run
```

Asset and image preparation require `KINEX_SIM_BEHAVIOR_ACCEPT_LICENSE=YES`
(`kinex-sim prepare behavior --project ../kinex-sim`). Recording availability and evidence validity are
reported separately from task success.
