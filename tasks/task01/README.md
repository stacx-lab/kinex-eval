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

Docker must be able to read the generated task directory: the owner service
bind-mounts `environment/sim`. On NFS homes with root-squash or restricted parent
directories, copy the generated numbered task directories to a daemon-readable
evaluation directory and run that snapshot. Put the job output there as well.
Keep the snapshot with its preparation receipt so later source changes cannot
silently change a running evaluation. CPU smoke output (`--out`) needs the same
mount visibility. A successful image build alone does not validate bind mounts.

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

Generated numbered task directories live in `generated/task01/` at the repository
root, which is ignored by Git. Authored family files stay in `tasks/task01/`.
`build.py` generates them; `harness/` owns lifecycle and verification.
Each step retains `verifier/episode.json` and private `evidence.tar.gz`;
Harbor records usage. `rlebench summarize jobs` combines these results.
There is no supplied RoboCasa oracle controller.

### Supplementary recording and review

The owner records two native camera streams, every control-interval MuJoCo
integration state, the initial binary model, and command timestamps in its
private evidence directory. This covers all agent harnesses without changing
their observations, step budgets, or native success predicates.
`verifier/artifacts.json` reports recording integrity separately from reward.
`verifier/workspace.tar.gz` and `workspace.json` preserve public task inputs and
the existing tools/skills/memos resources, with hashes and changes since the
previous episode. They do not introduce additional shared resource directories.
Sessions remain in Harbor's per-step `agent/` directory.

For the OpenFridge two-harness acceptance campaign, build a local review after
the jobs finish:

```sh
python tasks/task01/dev/review.py --jobs PATH_TO_JOBS --out PATH_TO_REVIEW \
    --image PREPARED_OWNER_IMAGE --gpu 0 --include-jobs KINEX_JOB CODEX_JOB
```

The review restores every saved integration state in the matching native
MuJoCo version, checks the restored vector, and renders each camera at 768 ×
768 with the original rendering options. This is native state playback, not
independent command resimulation. Use the owner image from the prepared task's
deployment receipt; task preparation refreshes the small RoboEnv runtime wheel
without rebuilding native dependencies. Changes to native dependencies still
require `prepare-sim`.
Edited videos combine both views at 4× simulation speed, omit synchronous
model waiting, and retain initial/final holds and a source timestamp map.
The site links edited and original videos, native verdicts, sessions, workspace
versions, text diffs, and private owner evidence. Explicit job selection keeps
setup-only failures separate; preserve and document those failures alongside
the formal jobs. It is a local inspection artifact; review
its evidence and session contents before any separate publication.

## CPU acceptance

```sh
python tasks/task01/dev/smoke.py --out .local/oracle-smoke
python tasks/task01/dev/smoke.py --out .local/kinex-smoke --kinex-scripted
```

These build Docker images and exercise a CPU toy world with two episodes.
The Kinex variant uses an offline scripted provider. They validate lifecycle,
workspace persistence, privacy, and scoring, not RoboCasa task competence.
GPU kitchen and paid-model evaluations are separate checks.
