# task08: LIBERO native control

RoboBridge exposes camera and robot proprioception observations with native values,
and control-step actions; privileged simulator state is omitted. This family
mirrors task02's curated instructions, task ordering, seed overrides, and selection:
**40 selected / 40 catalog tasks**, one episode, and a 28,800-second wall limit.
The native step budget is **600**; the interface is **OSC_POSE** at 20 Hz. Object poses and
concatenated state groups are not observable.

```bash
rlebench prepare-sim task08 --robobridge ../robobridge
rlebench prepare task08 --robobridge ../robobridge --kinex ../kinex
rlebench run task08 -a codex -m openai/MODEL --device cuda:0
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
