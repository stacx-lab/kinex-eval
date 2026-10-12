# Task 06: SIMPLE G1

All 12 SIMPLE decoupled G1 teleoperation tasks exposed by RoboEnv, with native
success predicates preserved. Five tasks use instruction clarifications declared
in the manifest: `transfer-between-tables`, `bend-pick-and-place`, `bend-handover`,
`pick-and-place-and-hug-container`, and `open-oven`. The remaining tasks retain
the upstream catalog instructions.

| Subtask | Task ID |
|---|---|
| 01 | `simple/xmove-pick` |
| 02 | `simple/transfer-between-tables` |
| 03 | `simple/bend-pick` |
| 04 | `simple/bend-pick-and-place` |
| 05 | `simple/bend-handover` |
| 06 | `simple/handover` |
| 07 | `simple/pick-and-place-and-hug-container` |
| 08 | `simple/close-door` |
| 09 | `simple/open-oven` |
| 10 | `simple/open-faucet` |
| 11 | `simple/push-office-chair` |
| 12 | `simple/open-trash-can` |

The default protocol is one fresh episode per task, seed 0, native domain
randomization level 0, stepped execution, and stop on native success. Each
episode uses 3,750 control intervals at 50 Hz (`75 × control frequency`),
with an eight-hour agent wall limit and spectator recording enabled. Native
standing initialization is outside that step budget. This is RoboEnv's metric
WBC practice protocol with a fixed benchmark control-time budget; it does not reproduce
the full SIMPLE policy-evaluation protocol or the separate SONIC evaluator's
demonstration-dependent limits. See [native budgets](../../docs/task-budgets.md).

MuJoCo owns physics; Isaac renders stereo RGB (`sim_mode: mujoco_isaac`). Arm
gravity compensation remains enabled. Kinex and ordinary Codex receive the
same public base, arm, hand, camera and world facts through their existing
workspace projections. Neither receives private initialization or scoring data.
RLE validates `roboenv/simple-record/3`, including the seed, environment,
control protocol, source/asset identities and initial integration-state hash.
The sealed owner verdict determines success; video availability is separate.

```sh
export OMNI_KIT_ACCEPT_EULA=YES
rlebench list task06
rlebench prepare-sim task06
rlebench prepare task06
rlebench run task06 -a kinex -m openai/MODEL --device cuda:0
rlebench run task06 -a codex -m openai/MODEL -e openai/api --device cuda:0
```

Preparation requires current RoboEnv and Kinex sources. Existing populated
`third_party/` snapshots are reused; preserve historical snapshots and select
current companions in a fresh preparation checkout before building. Both
simulator and task/agent images must be prepared before running. Use
`--dry-run` on a generated task set to inspect the selected agent without
launching containers or models. CPU generation and evidence checks do not
establish simulator boot, GPU rendering or task success.
