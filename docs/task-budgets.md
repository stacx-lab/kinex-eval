# Native episode budgets

The v0.10.0 benchmark runs one episode per task with seed **0**, a native step
budget of **300 × control frequency** for task01–04, and an independent **28,800-second**
agent wall-clock timeout. LIBERO uses official initial-state index **0**. BEHAVIOR uses training instance **0**, selected independently of
the seed, and retains the support-branch **50,000 action-frame** budget.

| Family | Control frequency | Native step budget | Nominal simulated time |
|---|---:|---:|---:|
| task01 / RoboCasa | 20 Hz | 6,000 | 300 seconds |
| task02 / LIBERO Long | 20 Hz | 6,000 | 300 seconds including initialization |
| task03 / RoboTwin | 25 Hz | 7,500 | 300 seconds |
| task04 / RoboDojo | 25 Hz | 7,500 | 300 seconds |
| task05 / BEHAVIOR | 30 Hz | 50,000 | approximately 1,667 seconds |
| task06 / SIMPLE G1 | 50 Hz | 10,000 | 200 seconds, excluding standing initialization |
| task07 / RoboBallet eight-arm | 10 Hz | 420 | 42 seconds |

Frequencies come from the pinned RoboEnv/native backends: RoboCasa's kitchen
`control_freq`, LIBERO's 20 Hz setup, RoboTwin's ten 0.004-second physics ticks
per action frame, and RoboDojo ARX X5's 25 Hz collection cadence. The manifests
and task YAMLs freeze the resulting integer budgets. These are native control
intervals or action frames, not model turns, tool calls or physics substeps.
LIBERO charges its five initialization frames, leaving 5,995 subsequent control
intervals; the benchmark does not add five frames or refund native accounting.
SIMPLE's fixed horizon is owned by its native backend; the task kwargs do not
pass an unsupported `max_steps` argument. RoboBallet also requires its fixed
420-frame horizon. Configurations that change either fixed limit are rejected
before preparation.

Execution is stepped. Buffered writes submit motion; world waits advance it.
Idle model reasoning does not advance physics. Native success, native failure,
explicit stop or budget exhaustion may end an episode early. An accepted device
write is not evidence of task completion. Report native outcomes, execution
errors, evidence validity and recording status separately.

The explicit RoboDojo practice budget must reach both the owner and native
EvalEnv counters. A runtime that clamps it to a shorter native default is
incompatible and fails the coordinator's startup check. This budget changes no
native success predicates and does not claim equivalence to official policy
benchmarks. Historical runs retain their original protocols. Regenerate images
and task packages before evaluating these definitions.
