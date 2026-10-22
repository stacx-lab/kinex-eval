# Task 11: Booster T2 household manipulation

Twelve T2 tasks use RoboEnv's existing Isaac Lab backend and Kinex device interface.
They cover touch, bimanual/ordered reaching, walking and lifting, can/apple placement
in a bowl, cross-table transport, upright transport, a round trip, two-object
delivery, sorting and swapping. These are versioned T2 tasks, not official SIMPLE
or Humanoid Everyday scores. New tasks require native validation before any
solvability claim.

The complete definitions and instructions live in this family's `catalog/`.
They select RoboEnv's single `t2-household` factory through `backend_kwargs.task_name`
and supply their scene and goals through `task_spec`. RoboEnv retains only two
standalone debug examples (reach-table and can-in-bowl); the other ten tasks do
not require provider catalog entries or task-specific Python modules. Native
scene construction, specification validation and success predicates remain in RoboEnv.

The default `0.1.0-realtime` protocol runs one fresh seed-0 episode per task with
native stop-on-success, recording, and a 3,600-second wall-clock deadline. Physics
continues during reasoning and tool calls; there is no frame cap. `stepped.yaml`
selects `0.1.0-stepped`: idle physics freezes and the budget is 18,000 control frames
(360 simulated seconds at 50 Hz), with the same wall deadline. The 100 standing
initialization frames are excluded. Report modes separately; they are not paired
measurements of equal physical exposure. One seed is an onboarding baseline,
not a robust multi-seed performance estimate.

Recording uses RoboEnv's three default spectator views: `third_person` (overview),
`head` (the head camera's optical mount), and `hand` (a close-up following both hands).
All three videos and their shared simulation timeline are retained in owner evidence
and exported by RLE-Bench. These spectator products do not add agent observations.
Prepare the simulator image again after updating RoboEnv to include these views.

```sh
rlebench list task11
rlebench prepare-sim task11 --roboenv ../RoboEnv
rlebench prepare task11 --variant t2-realtime --roboenv ../RoboEnv --kinex ../kinex
rlebench run .local/prepared/task11-t2-realtime -a kinex -m openai/gpt-6-astra --reasoning-effort high --device cuda:0
```

Use the selected prepared directory printed by `prepare` when running a variant.
Pass `--config tasks/task11/stepped.yaml` to preparation/generation for stepped
evaluation. The simulator build requires previously accepted Isaac Sim terms
and the independent, checksum-verified T2 asset depot prepared by RoboEnv. It
copies the depot into the image and requires no locomanip checkout or runtime mount.

RoboEnv owns physics, the fixed low-level controller, private state and success
predicates. This family owns the protocol, instruction, image preparation, owner
evidence validation and agent workspaces. Public geometry is copied via RoboEnv's
portable-resource manifest. Verification checks the retained reset snapshot even
when realtime physics has advanced before the agent connects. Owner verdict,
controller completion, replay, usage and media remain separate reported facts.
