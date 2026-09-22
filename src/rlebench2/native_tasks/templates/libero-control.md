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
