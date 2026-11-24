${goal}

The simulator is running in ${execution_mode} mode. Physics advances only through `world.wait`; `world.budget` reports the time used and allowed. Do not launch a new simulator or reset the episode.

No human is available; your final response ends the episode and the verdict is final. device_stop holds motion without ending the episode or resetting the world — after a fault, diagnose and keep recovering while budget remains.

Do not access hidden simulator state, object state, or verifier data.
Do not use external web resources.
