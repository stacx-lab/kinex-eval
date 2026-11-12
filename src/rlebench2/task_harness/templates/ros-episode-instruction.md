# Task: ${task_id}

${goal}

## Work to do

Solve the task efficiently using the running rosbridge environment. Follow the
task instruction above, including its completion requirements. Read `harness.md`
and the device profiles for public interfaces, units and calibrated frames.
Reuse your saved tools, skills, and memos.

## Limits

You have ${max_steps} ${step_unit}. The execution mode is `stepped`: physics is
frozen while idle. Use `world.wait` with `duration_s` to advance the native clock.
Joint targets are ROS JointTrajectory messages; gripper targets use the units
declared in their profiles. Reads and command publication do not advance physics.
Waits are sequential; concurrent waits are rejected. A command or elapsed time
does not prove arrival; inspect measured feedback. Device stop holds the device
without ending the episode. The safety timeout is ${timeout_seconds} seconds.
Do not launch or reset a simulation.

## Completion

Return when finished. The owner finalizes the episode and reads its native
verdict. An interrupted or rejected wait does not establish task success. The
native step limit stops physics even if your requested wait is longer.

## Saved resources

${saved_resources}

## Robot and device access

${environment_description}
