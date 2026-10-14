# Task 06: SIMPLE G1

All 12 SIMPLE decoupled G1 teleoperation tasks exposed by RoboEnv, with native
success predicates preserved. Five tasks use instruction clarifications declared
in the manifest: `transfer-between-tables`, `bend-pick-and-place`, `bend-handover`,
`pick-and-place-and-hug-container`, and `open-oven`. The remaining tasks retain
the upstream catalog instructions.

See the [catalog](catalog/) and [manifest](manifest.yaml) for task membership.

The default protocol is one fresh episode per task, seed 0, native domain
randomization level 0, stepped execution, and stop on native success. Each
episode uses 3,750 control steps at 50 Hz (`75 × control frequency`),
with an eight-hour agent wall limit and spectator recording enabled. Native
standing initialization is outside the control-step budget. This is RoboEnv's
metric WBC practice protocol with a fixed control budget; it does not reproduce
the full SIMPLE policy-evaluation protocol or the separate SONIC evaluator's
demonstration-dependent limits. See [control budgets](../../docs/task-budgets.md).

MuJoCo owns physics; Isaac renders stereo RGB (`sim_mode: mujoco_isaac`). Arm
gravity compensation remains enabled. Kinex and Codex receive the
same public base, arm, hand, camera and world facts in their agent
workspaces. Neither receives private initialization or scoring data.
Verification checks the seed, environment, control protocol, source and asset
identities, and initial state hash.
The sealed owner verdict determines success; video availability is separate.

```sh
export OMNI_KIT_ACCEPT_EULA=YES
rlebench list task06
rlebench prepare-sim task06
rlebench prepare task06
rlebench run task06 -a kinex -m openai/MODEL --device cuda:0
rlebench run task06 -a codex -m openai/MODEL -e openai/api --device cuda:0
```

Prepare both simulator and task images with the selected companion sources
before running.
`--dry-run` inspects a generated task set without launching containers or models.
See [execution and evidence](../../docs/architecture.md) for task preparation and evidence.
