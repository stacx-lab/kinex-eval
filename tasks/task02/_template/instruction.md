# Task: ${task_id}

${goal}

## Work to do

Solve the task efficiently. The simulation is already running.
Use `roboenv describe` to inspect the goal and context, and reuse your saved
tools, skills, and memos.

## Limits

You have ${max_steps} native control steps. Simulation is synchronous: each
accepted device write advances one control interval, while other devices retain
their active commands. Reads do not advance physics. The safety timeout is
${timeout_seconds} seconds, including updates to saved resources.
Do not launch or reset a simulation.

## LIBERO control and completion checks

Gripper +1 closes, -1 opens, and 0 retains the accumulated actuator target.
Gripper stop resets the target to measured finger positions and can weaken a
held grasp. Arm stop affects only the arm. Check measured pose, finger aperture,
a small lift, and fresh images before assuming a grasp. Re-observe after stalls
or object motion; account for the whole gripper around fixtures. Pair wrist
images with the arm pose measured while stationary.

Before ending, check every requested object relation and fixture state using
fresh public observations. Tool acceptance or an error-free program does not
prove completion. If uncertain and time remains, re-observe and correct the
attempt. Native predicates are unchanged; private verifier state is unavailable.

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
