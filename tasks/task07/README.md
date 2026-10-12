# Task 07: RoboBallet eight-arm reaching

This family is temporarily paused in the default benchmark (`selection: []`).
Its catalog and native protocol are retained. To resume, use an alternate
manifest with an explicit selection or pass task IDs to `rlebench prepare --ids`.
The commands below apply after opting back in.

One task, `isaaclab/roboballet-eight-arm`, using RoboEnv's
`isaaclab/isaaclab-roboballet-eight-panda` robot catalog. Eight Panda arms share
one clock and must complete all 40 oriented tool-tip targets, finish their
dwell intervals, and return home. The native instruction is retained verbatim.

The manifest selects one fresh episode, seed 0, target set 1, stepped execution,
stop on success, spectator recording, and an eight-hour agent wall limit.
Target-set selection is independent of the agent seed. The fixed native
horizon is 420 frames at 0.1 seconds per frame (42 simulation seconds).
Acceptance, dwell, collision rollback and home return remain owned by RoboEnv.

This follows the current RoboEnv adaptation: the original MuJoCo kinematic
and collision model with an Isaac Lab scene for observations, including the
documented 0.6 m workpiece translation. It is not a PhysX reproduction or a run
of the paper's learned policy. The read-only workcell device exposes the same
public problem and configuration checks to Kinex and ordinary Codex; agents
choose assignments, schedules and motion programs themselves.

RLE validates the current `roboenv/roboballet-record/1` owner record, including
target set, seed, native horizon, source and asset identities, and the initial
state hash. The benchmark reward is binary native completion. The owner's
partial reward (completed targets / 41 until full completion) is retained as
`native_reward`; it is not counted as a successful episode. Owner evidence
also retains target progress, home return, dwell and collision telemetry.

```sh
export OMNI_KIT_ACCEPT_EULA=YES
rlebench list task07
rlebench prepare-sim task07
rlebench prepare task07
rlebench run task07 -a kinex -m openai/MODEL --device cuda:0
rlebench run task07 -a codex -m openai/MODEL -e openai/api --device cuda:0
```

The simulator build installs the current Isaac Lab environment and prepares
RoboEnv's checksum-pinned RoboBallet archive. Existing populated `third_party/`
snapshots are reused; preserve historical snapshots and select current sources
in a fresh preparation checkout before building. Old experiment task packages
and images are not updated by adding this family. CPU catalog, generation and
verifier checks do not certify GPU execution or a successful agent rollout.
