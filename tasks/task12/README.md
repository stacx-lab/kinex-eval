# RoboTwin 2.0-Plus

The 50 RoboTwin evaluation tasks, ALOHA AgileX embodiment, across eight separate
native configurations: clean, vision noise, lighting, camera, robot state,
background, objects, and language. Source and asset revisions are pinned by
rosbridge's `robotwin-plus` manifest. This family requires `--provider rosbridge`.

Each task/configuration has an explicit catalog ID. Select IDs in a runtime
benchmark manifest or with `--ids`; no perturbation is silently mixed into task03.
Instructions come from the native episode language generator or the native
R1/R2/R3 pool and are resolved identically for every agent. RGB comes from native
`get_obs()`, including sensor noise. Repeated camera reads at one control frame
reuse that observation. Spectator videos and geometric depth remain uncorrupted.

Control uses the same 25 Hz joint/gripper interface and native success predicates
as task03. Limits and retained task03 seed choices are explicit in `manifest.yaml`;
these device-control evaluations are distinct from upstream's variable-duration
policy `take_action` protocol and its expert-success seed filtering.
The native episode index follows the requested seed, as in the existing
rosbridge RoboTwin backend. Upstream perturbations that cycle by episode index
therefore follow that seed; a single-seed run does not cover every noise type.

Prepare assets with `rosbridge prepare robotwin-plus`, then run
`rlebench prepare-sim task12 --provider rosbridge` and
`rlebench prepare task12 --provider rosbridge`. Background textures require the
additional pinned 10.97 GB archive. Preparation fails if required assets are
missing; evaluation never substitutes clean observations or another source tree.
