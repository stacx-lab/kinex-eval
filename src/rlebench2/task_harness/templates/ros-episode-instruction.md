# Task: ${task_id}

${goal}

## Work to do

Solve the task efficiently using the running kinex-sim environment. Follow the
task instruction above, including its completion requirements. Read `harness.md`
and the device profiles for public interfaces, units and calibrated frames.
Reuse your saved tools, skills, and memos.

## Limits

You have ${max_steps} ${step_unit}. In stepped mode the world rests between
actions. In Kinex, `await world.now()` reports `used_s` and `max_s` in seconds.
Awaiting a device goal or `world.wait(seconds)` advances world time. After
sending a topic command, advance time and read fresh feedback before relying
on its effect. The wall-time limit is ${timeout_seconds} seconds. Use the current
episode throughout.

## Completion

Check the requested conditions against public observations. Inspect the result of
each action before a dependent motion. If an attempt falls short, use measured
feedback to adjust and try again while interaction is possible. A short remaining
budget is a reason to prioritize the next action. Your final response ends the
episode. Summarize the evidence for completion or the requirements still unmet
when the environment ends or further interaction is prevented. The owner
determines the native verdict.

## Saved resources

${saved_resources}

## Robot and device access

${environment_description}
