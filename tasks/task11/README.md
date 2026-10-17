# Task 11: RoboCasa365

All 365 official RoboCasa365 tasks (RoboCasa v1.0.1, the version RoboEnv pins) in task01's format: the
Panda–Omron embodiment, one episode with seed 0, a 6,000-step budget (300 × 20 Hz), stepped execution, native
stop-on-success and an eight-hour agent wall limit, on task01's RoboCasa simulator base. Native success predicates
are unchanged. See the [catalog](catalog/README.md) for membership, activity and goal source.

Goals: task01's ten tasks keep their reviewed goals and bindings. A task whose native language is static text
gets that text. Every other task's goal is the episode's own native instruction (RoboCasa's `ep_meta` lang, bound
through `native_instruction`): its scene-sampled names come from the simulator, exactly as RoboCasa words them.
These goals are not reviewed for ambiguous completion conditions the way task01's are.

```sh
make sim-robocasa   # shared with task01
.venv/bin/rlebench prepare task11
.venv/bin/rlebench list task11
```
