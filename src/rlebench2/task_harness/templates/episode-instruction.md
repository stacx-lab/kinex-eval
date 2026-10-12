# Task: ${task_id}

${goal}

## Work to do

Solve the task efficiently. The simulation is already running.
Follow the task instruction above, including its completion requirements.
Use `roboenv describe --endpoint "$$ROBOENV_ENDPOINT"` to inspect the environment
and public task context. Its native instruction is reference text; the task
instruction above already includes this episode's required assignments.
Reuse your saved tools, skills, and memos.

## Limits

You have ${max_steps} ${step_unit}. Execution mode is `stepped`: idle simulation
is frozen. Joint and gripper writes use `actions` and `duration_s` to submit a buffer and
return immediately. Call the world's `wait` action with `duration_s` to advance
simulation time and execute pending buffers; concurrent waits share the same
clock. Reads and writes do not advance physics by themselves. Submission or
elapsed time does not prove arrival; inspect measured feedback. Device stop
affects only its declared scope without ending the episode. The safety timeout is
${timeout_seconds} seconds, including updates to saved resources.
Do not launch or reset a simulation.

${control_guidance}

## Completion

Use `roboenv status --endpoint "$$ROBOENV_ENDPOINT" --json` to check the simulation
state and remaining budget. It does not report success or failure. When finished,
call `roboenv stop --endpoint "$$ROBOENV_ENDPOINT" --json` to finalize the attempt
and receive the final judgment. Stopping does not grant a retry. If the simulation
has already terminated, use the same stop command to retrieve its final judgment.

## Saved resources

${saved_resources}

## Robot and device access

${environment_description}
