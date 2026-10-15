# task09: RoboTwin native control

RoboBridge exposes camera and robot proprioception observations with native values,
and control-step actions; privileged simulator state is omitted. This family
mirrors task03's curated instructions, task ordering, and selection:
**50 selected / 50 catalog tasks**, one episode, and a 28,800-second wall limit.
The native step budget is **400–1,700 per task**; the interface is **absolute joint/gripper
targets (qpos)**, one 25 Hz control interval (10 physics ticks) per action without
trajectory planning. EE actions are unsupported.
The [manifest](manifest.yaml) uses default seed 0 with 18 task overrides;
[fixed evaluation seeds](../../docs/task-seeds.md) lists all values, including
the three tasks whose seeds differ from task03.

```bash
rlebench prepare-sim task09 --robobridge ../robobridge
rlebench prepare task09 --robobridge ../robobridge --kinex ../kinex
rlebench run task09 -a codex -m openai/MODEL --device cuda:0
```

Prepare the corresponding RoboBridge asset depot first. Simulator images include
the pinned sources, patches, isolated dependencies and assets; runtime host mounts
are unnecessary. Existing staged companions are reused by preparation.

Task YAMLs contain `id`, `instruction`, `seed`, and `backend_kwargs`.
`backend_kwargs.max_steps` freezes each budget; manifest per-task limits supply the
effective episode override. Simulator initialization never silently substitutes
seeds. Curated scene placeholders resolve before the agent starts.

Agents receive `harness.md` with native action/observation specifications and
calibration. Both `from robobridge import obs, act, status` and the `robobridge` CLI
read `ROBOBRIDGE_CONNECTION_FILE` automatically. Owner operations are private.
Native success is graded from sealed owner evidence, with failed/unstable episodes
invalidated. Videos are encoded from the camera frames captured after reset and every
control step, played at the control rate.

Version: `0.10.4-robobridge`. See [native integration](../../docs/robobridge.md).
