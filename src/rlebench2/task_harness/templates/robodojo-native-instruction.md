${goal}

Work in the running ${execution_mode} world. Read `await world.now()` for the seconds used (`used_s`) and allowed (`max_s`). Physics advances while you await a device goal or `world.wait(seconds)`. Use only public device feedback and observations. Do not reset the episode, inspect hidden state or verifier data, or use the web.

Issue ordered goals separately. After grasping, inspect the result, measured opening and a fresh camera view before lifting. Watch whether the object moves with the gripper. After releasing, check that the object is supported before retreating. If the view is unclear, inspect another camera. If a motion falls short or a grasp misses, use the feedback to change the approach before trying again.

Check each required placement, orientation, support relation and process step. If the task requires the arms to return home, observe their starting poses before moving and verify both position and orientation on return. Keep working while a requirement is unmet or uncertain and interaction remains possible, even if the remaining time looks short.

Your final response ends the episode. Give it once public evidence supports every requirement, or when native termination, an enforced limit, an environment failure or an operator stop prevents further interaction. Report what you verified and what remains uncertain. A terminal message reports only that the episode ended. The owner determines the official outcome.
