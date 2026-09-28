# Task 01 — RoboCasa

Solve one kitchen task across a configurable sequence of episodes (three by
default). Each episode starts a fresh conversation and initialization while
retaining tools, skills, and memos.
Only owner-verified native success determines the reward.

## Run

```sh
make sim-robocasa
make task01
rlebench run task01 -a kinex -m openai/MODEL --device cuda:0
```

See [agents and endpoints](../../docs/agents.md) for credentials and other agents.
Run a single task with `task01/01-load-condiments-in-fridge`. Rebuild only generated files with
`make task01-assets`. Cleanup and image preparation are described in the
[root README](../../README.md).

Docker must be able to read the generated task directory: the owner service
bind-mounts `environment/sim`. On NFS homes with root-squash or restricted parent
directories, copy the generated numbered task directories to a daemon-readable
evaluation directory and run that snapshot. Put the job output there as well.
Keep the snapshot with its preparation receipt so later source changes cannot
silently change a running evaluation. A successful image build alone does not
validate bind mounts.

## Protocol

[manifest.yaml](manifest.yaml) defines the protocol. Use `--config PATH` on
`prepare` or `generate` to override it. Keep per-run copies under ignored `.local/`.
Set `protocol.episodes` and an equally sized `protocol.seeds` list together.
Select subtasks with `selection: [NATIVE_TASK_ID, ...]` in that config or `--ids`
on `prepare`, `generate`, or `run`; the curated catalog does not fix the run size.

| Setting | Default |
|---|---|
| Episodes / seeds | 3 / `[0, 1, 2]` |
| Step budget | 10,000 native control intervals per episode |
| Clock | Synchronous |
| Terminal condition | Native success, step exhaustion, or explicit stop |
| Safety timeout | 8 hours per episode |
| Reward | Successful episodes / configured episode count |

The budget allows 500 seconds of simulated action at 20 Hz; see
[budget rationale](../../docs/task-budgets.md).

Reads and local IK/FK are free; writes consume native control steps. Success on
the final allowed step counts. Terminal worlds reject further motion.
`roboenv status` reports state/budget; only `roboenv stop` returns the judgment.
The verifier finalizes unfinished worlds and stops later episodes if evidence
is invalid. Agent-written claims never establish success.

The [curated catalog](catalog/README.md) contains eight composite tasks:
LoadCondimentsInFridge, FilterMicrowavableItem, StoreDumplings, DivideBuffetTrays,
MakeCheesecakeFilling, MultistepSteaming, ScalePortioning, and ScrubCuttingBoard.
They cover rearrangement, selective removal, counting, category sorting,
appliance control, ordered state changes, weighing, and contact tool use.
Scene-specific object names and burner targets come from the current native goal
exposed by `roboenv describe`; catalog instructions supply the reviewed clarifications.
RoboEnv discovery checks availability without changing benchmark membership.
All tasks use the Panda–Omron embodiment.

## Workspace and evidence

Other agents receive `instruction.md`, `harness.md`, `tools/`, `skills/`, and
`memos/`. The Kinex setup hook converts these to its `.kinex` layout. Every
agent sees the same public facts and updates learned resources in place.
See [architecture](../../docs/architecture.md) for the setup sequence.

Generated numbered task directories live in `generated/task01/` at the repository
root, which is ignored by Git. Authored family files stay in `tasks/task01/`.
`build.py` binds the shared `rlebench2.native_tasks` generator, coordinator and verifier.
Each step retains `verifier/episode.json` and private `evidence.tar.gz`;
Harbor records usage. `rlebench summarize jobs` combines these results.
There is no supplied RoboCasa oracle controller.

### Supplementary recording

The owner records two native camera streams, every control-interval MuJoCo
integration state, the initial binary model, and command timestamps in its
private evidence directory. This covers all agent harnesses without changing
their observations, step budgets, or native success predicates.
`verifier/artifacts.json` reports recording integrity separately from reward.
`verifier/workspace.tar.gz` and `workspace.json` preserve public task inputs and
the existing tools/skills/memos resources, with hashes and changes since the
previous episode. They do not introduce additional shared resource directories.
Sessions remain in Harbor's per-step `agent/` directory.
