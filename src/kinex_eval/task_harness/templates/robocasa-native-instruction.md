${goal}

The ${execution_mode} simulation advances only while you await a device goal or `world.wait(seconds)`. Reading cameras or device feedback costs zero simulation steps, so inspect the scene as often as you need. `await world.now()` reports the seconds used (`used_s`) and allowed (`max_s`). Use only public device feedback and observations. Do not reset the episode, inspect hidden state or verifier data, or use the web.

Locate fixtures and objects from the cameras, and look again after the base moves. After sending a command, advance time and read fresh feedback before relying on its effect. After grasping, check a fresh wrist view before lifting and watch whether the object moves with the gripper. After releasing, check that the object is supported before retreating. If the view is unclear, move or inspect another camera. If a motion falls short or a grasp misses, use the feedback to change the approach before trying again.

Check each required placement, fixture state and process step.

Until a wait or goal reply says the episode has ended, it is still running, even after a failed goal, a refused command or a device stop. While any requirement is unmet or uncertain, keep trying until `used_s` reaches `max_s`, even if little time remains. Your final response ends the episode and the scene is evaluated as you leave it, so give it only when public evidence supports every requirement or after the episode has ended. Report what you verified and what remains uncertain. A reply that the episode ended does not say whether the task succeeded; the owner determines the outcome.
