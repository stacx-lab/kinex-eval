# Native episode budgets

These are deliberately generous RLE practice horizons. They reserve physical
execution time for exploration, repositioning and corrections while preserving
native success predicates. They are not official policy-evaluation horizons or
limits calibrated from a measured cap-failure rate. Manifests and catalog YAMLs
freeze the values; generation never recalculates them from a moving upstream.

| Family | Control frequency | Native intervals per episode | Simulated action time |
|---|---:|---:|---:|
| task01 / RoboCasa | 20 Hz | 20,000 | 16 min 40 sec |
| task02 / LIBERO Long | 20 Hz | 20,000 | 16 min 40 sec, including five initialization frames |
| task03 / RoboTwin | 25 Hz | 10,000–12,000 | 6 min 40 sec–8 min |
| task04 / RoboDojo | 25 Hz | 10,000–14,000 | 6 min 40 sec–9 min 20 sec |
| task05 / BEHAVIOR | 30 Hz | 80,000–140,000 | 44 min 27 sec–77 min 47 sec |

RoboCasa's pinned kitchen defaults are 20 Hz and a 1,000-step horizon; RoboEnv
uses `ignore_done=True` and enforces the explicit RLE budget. Its 20,000-step
allowance provides room for mobile kitchen exploration and repeated manipulation.
LIBERO's joint-device path runs at 20 Hz and includes five settling frames in
its counter. The same 1,000 seconds gives its multi-object tasks substantial
correction time. LIBERO still supports an explicitly requested null horizon;
the current default is finite.

RoboTwin and RoboDojo use `max(10,000, 10 * upstream_task_limit)` as a conservative
selection rule. Upstream policy-frame limits are reference values, not a claim
that those policies and RLE device writes perform equivalent actions:

- RoboTwin's `_eval_step_limit.yml` gives 900 / 1,200 / 1,200 / 700 / 600 for
  hanging mug, stacking three blocks, stacking three bowls, cabinet placement
  and microphone handover. The two stacking tasks receive 12,000; others 10,000.
- RoboDojo's native task classes give 1,400 / 500 / 300 / 800 / 400 for toast,
  clothes, key, laptop/headphones and pouring. Toast receives 14,000; others
  10,000. The explicit budget overrides both the owner and native EvalEnv horizon.
  ARX X5 collects actions at 25 Hz over 0.004-second physics steps.

BEHAVIOR's pinned `docs/challenge/task_data.json` lists demonstration durations
of 527–869 seconds for these activities. Use five times that duration at 30 Hz,
rounded up to the next 10,000 frames:

| Activity | Gallery demonstration seconds | RLE frames |
|---|---:|---:|
| `assembling_gift_baskets` | 869 | 140,000 |
| `canning_food` | 766 | 120,000 |
| `make_pizza` | 640 | 100,000 |
| `clean_up_your_desk` | 714 | 110,000 |
| `sorting_household_items` | 527 | 80,000 |

These gallery durations are a planning reference, not the evaluator's mean human
trajectory statistics. The official evaluator independently defaults to 1.5 times
mean human demonstration length ([evaluation rules](https://behavior.stanford.edu/challenge/evaluation.html)).

All families retain synchronous control, native stop-on-success, and an
independent 28,800-second wall-clock guard. Reads and model thinking do not consume
action frames; tool calls can consume many frames. Native failure or explicit
stop can finish early. Larger caps do not guarantee solvability or prevent the
wall-clock guard from ending a run. Report `step_limit` separately from other
terminal reasons when evaluating whether these allowances need adjustment.
