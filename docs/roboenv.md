# RoboEnv contract

RLE-Bench uses RoboEnv's SDK, CLI, catalog, and device exports directly.
It never imports `roboenv.harbor` or that package's Kinex integration.

- `launch` accepts the task YAML, catalog, native interpreter, runtime root,
  and explicit Python paths. The owner alone chooses task parameters and seeds.
- Bounded episodes enforce `max_steps` and `stop_on_success` in the world owner.
- `status` exposes lifecycle and budget, without success/failure metrics.
  `stop` finalizes the assigned world and returns its native judgment.
  Both CLI commands accept `--port` or `--endpoint`.
- Stopping releases the simulator worker; the supervisor retains idempotent
  stop/status responses until owner close. Clients cannot reset or restore.
- Private `terminal.json` and the action journal provide verifier evidence.
  Public responses omit owner observations, hidden seeds, and verdict metrics
  until explicit stop.
- `export_documentation` publishes live device facts, schemas, and connection
  metadata. Standard workspaces use its self-contained `harness.md`; Kinex
  projects the same facts into profiles and drivers under `.kinex/devices/`.

Simulator images contain their native dependencies and verified assets;
runtime does not rely on host depots. The task owner layer installs current
SDK/benchmark code over that base. Kinex's Python helpers come from its shared
agent-image installation, rather than copies in each generated task.
