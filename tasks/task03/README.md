# RoboTwin 2.0-Plus

The 50 RoboTwin evaluation tasks, ALOHA AgileX embodiment, across eight separate
native configurations: clean, vision noise, lighting, camera, robot state,
background, objects, and language. Source and asset revisions are pinned by
rosbridge's `robotwin-plus` manifest.

Each task/configuration has an explicit catalog ID. Select IDs in a runtime
benchmark manifest or with `--ids`; no perturbation is silently mixed into task01.
Instructions come from the native episode language generator or the native
R1/R2/R3 pool and are resolved identically for every agent. RGB comes from native
`get_obs()`, including sensor noise. Repeated camera reads at one control frame
reuse that observation. Spectator videos and geometric depth remain uncorrupted.

Control uses the same 25 Hz joint/gripper interface and native success predicates
as task01. Limits and retained task01 seed choices are explicit in `manifest.yaml`;
these device-control evaluations are distinct from upstream's variable-duration
policy `take_action` protocol and its expert-success seed filtering.
The native episode index follows the requested seed, as in the existing
rosbridge RoboTwin backend. Upstream perturbations that cycle by episode index
therefore follow that seed; a single-seed run does not cover every noise type.

Prepare assets with `rosbridge prepare robotwin-plus`, then run
`rlebench prepare-sim task03 --provider rosbridge` and
`rlebench prepare task03 --provider rosbridge`. Background textures require the
additional pinned 10.97 GB archive. Preparation fails if required assets are
missing; evaluation never substitutes clean observations or another source tree.

The default catalog retains native instructions. A separate runtime benchmark
may declare `protocol.instruction_templates` for selected IDs, list those IDs in
`instruction_overrides`, and supply their matching `instruction_bindings`.
This changes the effective generated goal without editing the native catalog.
Use a distinct benchmark name/version and preparation variant for that protocol.
Native language text is treated as a complete sentence, including literal braces;
scene-bound templates still reject unresolved placeholders.

## RLE instructions

[manifest-rle.yaml](manifest-rle.yaml) supplies reviewed RLE goals for all 400
entries, including the 50 `demo_language_plus` entries. It follows task01's
instruction style, with additional release/orientation requirements and public
target descriptions where the native predicate or cluttered scene requires them.
The 50 task goals match [Hard](../task02/README.md). Native predicates, observations,
task/configuration IDs, seeds, episode counts and control budgets are unchanged.

The language configuration receives the same explicit task goal as the other
seven configurations. This is a normalized RLE language protocol, not the
upstream R1/R2/R3 language-robustness test. Keep its results separate from native
Plus. Original native text and the rendered RLE goal are retained in
`instruction.json`; native text is not appended to the agent's goal.

```sh
rlebench list task03 --config tasks/task03/manifest-rle.yaml
rlebench prepare-sim task03 --provider rosbridge
rlebench prepare task03 --provider rosbridge --variant rle \
  --config tasks/task03/manifest-rle.yaml
rlebench run generated/task03-rle -a kinex -m openai/MODEL \
  --reasoning-effort high --device cuda:0 --dry-run
```

Remove `--dry-run` to evaluate after checking the prepared images and credentials.
Rebuild the simulator base after rosbridge source changes; a preexisting image
does not acquire the new public object bindings by regenerating tasks alone.
programVLA's standalone evaluator reads this same manifest when it is selected as
the `benchmark`; no separate instruction mapping is kept.
