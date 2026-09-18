# Task 01 — RoboCasa

Solve one kitchen task across five episodes. Each episode starts a fresh
conversation and initialization while retaining tools, skills, and memos.
Only owner-verified native success determines the reward.

## Run

```sh
make sim-robocasa
make task01
rlebench run task01 -a kinex -m openai/MODEL --device cuda:0
```

See [agents and endpoints](../../docs/agents.md) for credentials and other agents.
Run a single task with `task01/01-open-fridge`. Rebuild only generated files with
`make task01-assets`. Cleanup and image preparation are described in the
[root README](../../README.md).

## Protocol

[manifest.yaml](manifest.yaml) defines the protocol. Use `--config PATH` on
`prepare` or `generate` to override it.

| Setting | Default |
|---|---|
| Episodes / seeds | 5 / `[0, 1, 2, 3, 4]` |
| Step budget | 5,000 native control intervals per episode |
| Clock | Synchronous |
| Terminal condition | Native success, step exhaustion, or explicit stop |
| Safety timeout | 8 hours per episode |
| Reward | Successful episodes / 5 |

Reads and local IK/FK are free; writes consume native control steps. Success on
the final allowed step counts. Terminal worlds reject further motion.
`roboenv status` reports state/budget; only `roboenv stop` returns the judgment.
The verifier finalizes unfinished worlds and stops later episodes if evidence
is invalid. Agent-written claims never establish success.

The [curated catalog](catalog/README.md) contains OpenFridge, CloseCabinet,
TurnOnStove, PickPlaceCounterToDrawer, and PickPlaceMicrowaveToCounter.
RoboEnv discovery checks availability without changing benchmark membership.
All tasks use the Panda–Omron embodiment.

## Workspace and evidence

Other agents receive `instruction.md`, `harness.md`, `tools/`, `skills/`, and
`memos/`. The Kinex setup hook converts these to its `.kinex` layout. Every
agent sees the same public facts and updates learned resources in place.
See [architecture](../../docs/architecture.md) for the setup sequence.

Generated numbered task directories sit beside the authored family files.
`build.py` generates them; `harness/` owns lifecycle and verification.
Each step retains `verifier/episode.json` and private `evidence.tar.gz`;
Harbor records usage. `rlebench summarize jobs` combines these results.
There is no supplied RoboCasa oracle controller.

## CPU acceptance

```sh
python tasks/task01/dev/smoke.py --out .local/oracle-smoke
python tasks/task01/dev/smoke.py --out .local/kinex-smoke --kinex-scripted
```

These build Docker images and exercise a CPU toy world with two episodes.
The Kinex variant uses an offline scripted provider. They validate lifecycle,
workspace persistence, privacy, and scoring, not RoboCasa task competence.
GPU kitchen and paid-model evaluations are separate checks.
