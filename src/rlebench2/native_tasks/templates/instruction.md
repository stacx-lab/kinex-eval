# Task: ${task_id}

${goal}

## Work to do

Solve the task efficiently. The simulation is already running.
Use `roboenv describe` to read the current native goal (including scene-specific labels) and context, and reuse your saved
tools, skills, and memos.

## Limits

You have ${max_steps} ${step_unit}. Simulation is synchronous: each
accepted device write advances one control interval, while other devices retain
their active commands. Reads do not advance physics. Device stop holds that device without ending the episode. The safety timeout is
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
