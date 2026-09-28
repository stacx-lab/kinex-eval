# Native episode budgets

These are deliberately generous RLE practice horizons. They reserve physical
execution time for exploration, repositioning and corrections while preserving
native success predicates. They are not official policy-evaluation horizons or
limits calibrated from a measured cap-failure rate. Manifests and catalog YAMLs
freeze the values; generation never recalculates them from a moving upstream.

| Family | Control frequency | Native intervals per episode | Simulated action time |
|---|---:|---:|---:|
| task01 / RoboCasa | 20 Hz | 10,000 | 8 min 20 sec |
| task02 / LIBERO Curated | 20 Hz | 5,000 | 4 min 10 sec, including five initialization frames |
| task03 / RoboTwin | 25 Hz | 10,000–12,000 | 6 min 40 sec–8 min |
| task04 / RoboDojo | 25 Hz | 10,000–14,000 | 6 min 40 sec–9 min 20 sec |
| task05 / BEHAVIOR | 30 Hz | 30,000–140,000 | 16 min 40 sec–77 min 47 sec |

RoboCasa's pinned kitchen defaults are 20 Hz and a 1,000-step horizon; RoboEnv
uses `ignore_done=True` and enforces the explicit 10,000-step RLE budget,
allowing 500 seconds of simulated action.
LIBERO's joint-device path runs at 20 Hz and includes five settling frames in
its 5,000-frame counter, leaving 4,995 control intervals after initialization.
LIBERO still supports an explicitly requested null horizon;
the current default is finite.

RoboTwin and RoboDojo use `max(10,000, 10 * upstream_task_limit)` as a conservative
selection rule. Upstream policy-frame limits are reference values, not a claim
that those policies and RLE device writes perform equivalent actions:

- RoboTwin's `_eval_step_limit.yml` gives 800 / 600 / 1,200 / 600 / 600 / 500 for
  block handover, dual-shoe placement, stacking three bowls, microphone handover,
  bin emptying and scanner alignment. Their RLE limits are
  10,000 / 10,000 / 12,000 / 10,000 / 10,000 / 10,000.
- RoboDojo's native task classes give 1,400 / 1,100 / 700 / 800 / 700 / 500 / 900 / 800
  in catalog order: toast preparation, language-conditioned classification,
  egg-holder filling, laptop/headphone storage, block swapping, xylophone playing,
  toolbox storage and language-conditioned pouring. Toast preparation receives
  14,000, classification 11,000, and the other tasks 10,000.
  The explicit budget overrides both the owner and native EvalEnv
  horizon. ARX X5 collects actions at 25 Hz over 0.004-second physics steps.

BEHAVIOR's pinned `docs/challenge/task_data.json` lists demonstration durations
of 177–869 seconds for these activities. Use five times that duration at 30 Hz,
rounded up to the next 10,000 frames:

| Activity | Gallery demonstration seconds | RLE frames |
|---|---:|---:|
| `assembling_gift_baskets` | 869 | 140,000 |
| `can_meat` | 395 | 60,000 |
| `moving_boxes_to_storage` | 487 | 80,000 |
| `clean_up_your_desk` | 714 | 110,000 |
| `setting_the_fire` | 304 | 50,000 |
| `clean_a_trumpet` | 177 | 30,000 |
| `slicing_vegetables` | 495 | 80,000 |
| `freeze_pies` | 415 | 70,000 |

These gallery durations are a planning reference, not the evaluator's mean human
trajectory statistics. The official evaluator independently defaults to 1.5 times
mean human demonstration length ([evaluation rules](https://behavior.stanford.edu/challenge/evaluation.html)).

All families retain synchronous control, native stop-on-success, and an
independent 28,800-second wall-clock guard. Reads and model thinking do not consume
action frames; tool calls can consume many frames. Native failure or explicit
stop can finish early. Larger caps do not guarantee solvability or prevent the
wall-clock guard from ending a run. Report `step_limit` separately from other
terminal reasons when evaluating whether these allowances need adjustment.
