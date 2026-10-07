# Task 02: LIBERO Long

All ten tasks of the official `libero_10` (Long) suite are included in native
order, named **LIBERO-10-01** through **LIBERO-10-10** (native task IDs 0–9).
Task IDs use `libero/libero-10-01` through `libero/libero-10-10`. Each task uses
its native Panda rig. Tasks 06, 07 and 08 use the matching
[BenchMend revisions](https://benchmend-gallery.static.hf.space/gallery/libero/index.html?version=revision);
the other instructions retain the pinned BDDL language. Native suite, task and
initial-state selectors are unchanged.

The [manifest](manifest.yaml) specifies one episode, seed 0, official initial-state
index 0, stepped execution, native stop-on-success, and an eight-hour agent wall
limit. The 6,000-step budget is 300 × 20 Hz and includes the five native
initialization frames. See [native budgets](../../docs/task-budgets.md).

The verifier checks suite/task/state selectors, seed, controller, asset and
initial-state hashes, terminal budget, owner journal and native verdict. A valid
unsuccessful episode scores zero; invalid evidence is reported separately.

```sh
make sim-libero
make task02
rlebench list task02
rlebench run task02 -a kinex -m openai/MODEL --device cuda:0 --dry-run
```

Preparation generates ignored Harbor packages under `generated/task02/`.
RoboEnv captures spectator MP4s during the episode; `verifier/evidence.tar.gz`
retains them with their native manifest and frame mapping. `artifacts.json`
reports recording status separately from the native score. There is no RLE
replay, offline render or video-editing stage. Container/GPU startup and measured
agent performance require their own validation.
