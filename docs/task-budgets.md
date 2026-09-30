# Native episode budgets

Every curated subtask in task01–task04 has a limit of **20,000 native steps per
episode**; task05 / BEHAVIOR uses **50,000 native action frames per episode**.
The family manifests and catalog YAMLs freeze these values, with no
per-subtask overrides. This is an RLE protocol choice, not an official benchmark
horizon or a limit calibrated from measured cap-failure rates.

| Family | Control frequency | Native intervals per episode | Simulated action time |
|---|---:|---:|---:|
| task01 / RoboCasa | 20 Hz | 20,000 | 16 min 40 sec |
| task02 / LIBERO Curated | 20 Hz | 20,000 | 16 min 40 sec, including five initialization frames |
| task03 / RoboTwin | 25 Hz | 20,000 | 13 min 20 sec |
| task04 / RoboDojo | 25 Hz | 20,000 | 13 min 20 sec |
| task05 / BEHAVIOR | 30 Hz | 50,000 | About 27 min 47 sec |

Equal step counts do not imply equal simulated time or equivalent actions across
backends. These are native control intervals or action frames, not model turns,
tool calls, or low-level physics substeps. LIBERO includes five settling frames
in its counter, leaving 19,995 control intervals after initialization. It still
supports an explicitly requested null horizon; the default is finite.
RoboDojo's explicit budget overrides both the owner and native EvalEnv horizon.

This policy replaces the previous family- and task-specific limits, including
the demonstration-duration-based BEHAVIOR allowances. The fixed BEHAVIOR
cap may truncate long activities; sufficiency has not been established by new
evaluations. Native success predicates remain unchanged. Family manifest versions
advance with this budget change so new configurations can be distinguished from
earlier runs. Existing generated packages and historical results retain their
original budgets; run `rlebench prepare taskNN` before using the new definitions.

All families retain synchronous control, native stop-on-success, and an
independent 28,800-second wall-clock guard. Reads and model thinking do not consume
action frames; tool calls can consume many frames. Native failure or explicit
stop can finish early. The cap does not guarantee solvability or prevent the
wall-clock guard from ending a run. Report `step_limit` separately from other
terminal reasons when evaluating this policy.
