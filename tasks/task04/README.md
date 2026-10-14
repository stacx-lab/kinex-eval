# Task 04: RoboDojo

All **54** tasks discovered from the pinned RoboDojo `task/RoboDojo/config/*.yml`
and matching task classes remain in the catalog, including `_random` variants.
The ten support-branch entries keep their numbered positions; remaining entries
follow in native-name order. The default manifest excludes the 12 `_random`
variants; `rlebench list task04` prints the **42 selected ordinary tasks**.
Only these 42 original tasks are run and published to Hugging Face, including
the instructions audit. The 12 random variants remain in the source catalog
for upstream correspondence and are excluded from HF task content.

Tasks use the ARX X5 rig and native saved-layout resets. The single episode uses
seed 0 as the native saved-layout selector. The reviewed tasks listed
in `protocol.instruction_overrides` use reviewed instructions that clarify the
native completion conditions. Every task uses its catalog instruction as the
authoritative goal. Four language tasks declare dynamic fields for categories,
target descriptions, or colors. Before the first model call, the owner fills
these fields from the initialized public `task.context`. `roboenv describe`
also exposes native text as reference; it never extends or replaces the catalog
goal. All other tasks, including all 12 `_random` variants, keep their catalog
text unchanged. Instruction changes do not alter native predicates, task
identities, layouts, or budgets.

The [manifest](manifest.yaml) uses a uniform `75 × control frequency` budget:
1,875 action frames at 25 Hz, with stepped execution, native stop-on-success and
an eight-hour agent wall limit. This is an explicit benchmark horizon, replacing
the native per-task `step_lim`. The explicit practice limit applies to both the
RoboEnv owner and native EvalEnv counters. All 54 catalog tasks, including the
12 random variants, use this budget. The random variants are excluded by default.
Native success and failure conditions remain unchanged. See
[native budgets](../../docs/task-budgets.md).

The verifier checks the effective saved layout, task and embodiment configuration,
initial-state hash, owner journal, terminal budget and native verdict. Native
partial reward is retained separately from binary success. Missing assets,
layouts or unsupported native rig configurations are initialization errors, not
scored task failures. Including every source task does not certify every task's
GPU initialization or solvability.

With existing Isaac license acceptance (`OMNI_KIT_ACCEPT_EULA=YES`):

```sh
make sim-robodojo
make task04
rlebench list task04
rlebench run task04 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

Image preparation acquires and verifies RoboEnv's public ARX asset closure;
YAM conversion is outside this embodiment. RoboEnv produces spectator MP4s
during execution. RLE archives those original files, native manifest and frame
mapping in `verifier/evidence.tar.gz`, reporting recording status separately in
`artifacts.json`. No offline replay/render/edit stage is used.
