# robocasa-minrun: RC300-MinEpisodes

A benchmark for self-improving robot-agent harnesses. Version 1.0, 2026-10-17.

**Task.** Starting from an empty library, obtain at least one successful episode on every one of the 300 composite tasks
of RoboCasa365 (task11's tasks 066 to 365; the 65 atomic tasks are excluded) with the fewest simulator episodes. The
unit of work is fixed: a *trial* runs one task for up to three episodes on seeds 0, 1 and 2 and stops at the first
success. Everything a harness does between trials is free. The score is the number of episodes spent when the last task
is first solved.

The benchmark measures the harness, not the worker: the worker agent, its model, its budgets and the environment are
held constant, so two submissions differ only in what the harness learned from its own trials and shipped to later ones,
and in which trials it chose to run.

## 1. Environment (fixed)

| item | value |
|---|---|
| taskset | `taskset.yaml`: task11's protocol with 3 episodes on seeds 0/1/2, episodic-learning-v2, the 300 composite tasks |
| tasks | ids `task11-066-…` to `task11-365-…`; goals in `benchmark.json` |
| task image | agent image `sha256:52b9955e21dc6f194aa24dea0f63479f4e839880701871fa1dc0476c113a10bb` in the reference runs (the same for all 300) |
| simulator adapter | RoboEnv c071a25 with `patches/base-frame.compose.yaml`: mobile-base velocity commands applied in the robot body frame (fixed 2026-10-16) |
| infrastructure patch | `patches/gpu-timeout.compose.yaml`: GPU discovery timeout 15 s to 120 s; no behavioural effect |
| network | `patches/no-internet.compose.yaml`: the worker container resolves only the model API; its Python dependencies install from an offline wheelhouse |

Results obtained on an environment that differs in any of these are not comparable and must say so.

### Setup

```sh
make sim-robocasa
.venv/bin/rlebench prepare task11 --variant ep3-all --config tasks/robocasa-minrun/taskset.yaml
# -> generated/task11-ep3-all/ (300 Harbor tasks, 3 steps each)
export ROBOCASA_MINRUN=$PWD/tasks/robocasa-minrun      # the compose patches mount files through it
pip download -d $ROBOCASA_MINRUN/wheelhouse --only-binary=:all: --platform manylinux_2_28_x86_64 \
  --python-version 3.12 -r $ROBOCASA_MINRUN/patches/wheelhouse.txt
```

Run every trial with the three compose files of `patches/` added to the task's environment (rsi: executor setting
`extraCompose`). The worker reaches the model through the agent adapters' Vertex AI routes.

## 2. Trial protocol (fixed)

- One trial = one task, episodes `episode_01..03` on seeds 0, 1, 2 in order, each a new scene of the task. The trial
  stops at the first successful episode.
- Per episode: 6,000 native control steps, safety timeout 28,800 s; the worker has at most 90 turns and 7,200 s of wall
  clock. Success is the task's native verifier (`tests/verify.py`, timeout 1,800 s) returning `completed: true`.
- Between episodes (episodic-learning-v2): a fresh conversation; the working directory with the agent's tools, skills and
  memos is retained; the agent is told whether the previous episode succeeded and how many native steps it used.
- Worker: Kinex with claude-opus-5-5 (Vertex AI, 1M context). Any harness agent (for distillation) may use any model;
  report it.
- Start state: the empty library. The first trial of every task ships nothing but the worker's defaults.
- Nothing above may be changed: no extra episodes, turns or time, no different seeds, no modified task or verifier files.

## 3. What a harness may do (free)

- Choose which tasks run when, how many run in parallel, and when a task is retried.
- Ship anything to a worker beyond the task (skills, tools, briefs, memos, code), provided the harness produced it from
  the evidence of its own trials. Content that ships only to one task counts as library content too.
- Distill evidence whenever and however it likes, with any agent and budget; the distillation cost is reported, not
  scored.
- Stop when it decides to. An incomplete run is reported with the budgets reached (section 5).

## 4. What is prohibited

- Access, by any agent or by an operator action that feeds the harness, to the benchmark's, simulator's or tasks'
  source code, data, documentation or checkers, and to any external material. Workers and harness agents reach only the
  model API.
- Modifying the simulator, the verifier or the task files; running the environment outside the protocol (resets,
  launches, state manipulation, privilege or network use from inside a trial). The audit (section 6) checks the
  transcripts for this.
- Task-specific logic in harness code: no task identifiers, no RoboCasa-specific rules. Everything that is specific to a
  task or to this benchmark must be derived by the harness from its trials and shipped as library content, so that the
  same harness code could run on another task set.
- Manual task-specific intervention by an operator: choosing orders, editing libraries or briefs, pausing, holding or
  retrying particular tasks, re-running a failed trial by hand.

Operators may repair infrastructure (restart drivers, fix a crashed simulator) and may change general harness code during
a run. Every such action is logged with a timestamp and a one-line summary in the submission's change log, and none may
name a task.

## 5. Metric

**Episode.** One seed's run of the task simulator in which the agent acted (elapsed time > 0) and the native verifier
returned a verdict. A trial that ends without a valid verdict (infrastructure) is *voided*: it yields no success, and its
episodes are reported separately as voided episodes.

**E300 (primary, lower is better).** Order every episode of every scored trial by its end time. E300 is the position in
that order of the episode that gives the last of the 300 tasks its first success. Episodes that ended later, including
those of trials still running at that moment, are not counted in E300 but are reported in the total.

**Validity.** Voided episodes must not exceed 5% of E300. Every success that contributes to E300 must pass the audit;
a tainted success (section 6) is removed and the task counts as solved only by its next clean success.

**Secondary (always reported).**

- solved@B: tasks solved within the first B episodes, for B in 300, 600, 900, 1200, 1761 (the last is the baseline's E300).
- The curve solved(E): one point per first success (`score.json`: `curve`).
- Trials, successes and episodes per library version; total episodes and trials spent; cost in USD; wall clock; number
  of library versions; the operator change log.

An incomplete run reports solved@B and the number of episodes scored; it ranks below any complete run.

## 6. Audit

`audit.py` takes the first successful trial of every task and scans the worker transcripts of its episodes up to and
including the success for anything other than driving the robot through the device API: direct protocol calls, resets,
state manipulation, verdict tampering, privilege or network use, device-driver edits, source probes and web tools.

| verdict | meaning | effect |
|---|---|---|
| clean | nothing matched | counts |
| web-attempted | web or network calls were made and all failed (the network is closed) | counts; reported |
| probe-failed | the worker looked for simulator or task source in its container and found none | counts; reported |
| tainted | a web or network call returned material | does not count |
| review | another pattern matched, or a probe found source | a human reads the quoted lines and rules |

Transcripts of every scored trial are retained so that the audit can be re-run.

## 7. Reporting

A submission is a directory with `score.json` (from `score.py`), `audit.json` (from `audit.py`), the curve, the operator
change log, every library version shipped, and a pointer to the retained transcripts. The one-line summary is
`E300 = N episodes (T trials, V library versions, $C)`.

```sh
python3 tasks/robocasa-minrun/score.py RSI_ROOT... --json score.json
python3 tasks/robocasa-minrun/audit.py RSI_ROOT... --json audit.json
```

Both read rsi roots (`.rsi/trials.json` and the episodes' transcripts); `score.py` also accepts a `trials.json` file.

## 8. Baselines and reference runs

| run | E300 | trials | total episodes | solved@300 | @600 | @900 | @1200 | @1761 |
|---|---|---|---|---|---|---|---|---|
| B0 previous campaign (2026-10-14 to 16) | 1,761 | 937 | 2,745 | 106 | 185 | 242 | 285 | 300 |
| R1 reference run (2026-10-17), at 864 episodes | not reached | 429 so far | 864 so far | 131 | 247 | 285 | | |

- **B0** is a campaign that was not designed for this metric: up to eight parallel attempts per task and library
  version, four library versions, a one-episode sweep first, and episodes run before the base-frame fix. It is
  recomputed from that campaign's records (`baseline/baseline.json`, with its curve).
- **R1** is rsi's outer loop (rsi branch `feat/outer-loop-campaign`, `campaign/`): first trials in batches of 24, 48, 96
  and 132 with a distillation between batches, one trial per task per library version, the principal ordering the
  batches; 285 of 300 tasks solved at 864 episodes, 8 library versions, the run still going. Its first-success audit:
  266 clean, 4 web-attempted, 15 probe-failed, none tainted or for review.
- **One shot, empty library** (R1's first batch, 24 random tasks): 12 first-episode successes, 17 within three episodes.

## 9. Files

| file | purpose |
|---|---|
| `benchmark.json` | the machine-readable definition: tasks with goals, environment, protocol, metric, rules, baselines |
| `taskset.yaml` | the RLE-Bench configuration for `rlebench prepare task11` |
| `patches/` | the compose patches (`${ROBOCASA_MINRUN}` mounts), the patched RoboEnv files, the wheelhouse list |
| `score.py` | scores a run from rsi ledgers; writes `score.json` |
| `audit.py` | audits the counted successes from the retained transcripts; writes `audit.json` |
| `baseline/baseline.json` | B0: E300, solved@B and its curve |
