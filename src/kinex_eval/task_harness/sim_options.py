"""A run's kinex-sim options: what `kinex-eval run --sim-KEY VALUE` names, passed through to kinex-sim.

kinex-eval does not interpret them. The seed and the configuration go to kinex-sim's launch and setup; a key the
simulator's manifest declares as a scene option goes into the launch's scene; every other key is a launch option
under its own name (execution_mode, early_stop, ...). kinex-sim refuses what it does not take.
"""
import copy
import json
import os

ENV = "KINEX_EVAL_SIM"


def load(environ=None):
    value = json.loads((os.environ if environ is None else environ).get(ENV) or "{}")
    if not isinstance(value, dict):
        raise ValueError(f"{ENV} must be a JSON object")
    return value


def apply(spec, options, scene_options=()):
    """A generated episode spec with a run's options over it."""
    if not options:
        return spec
    spec = copy.deepcopy(spec)
    launch = spec.setdefault("launch", {})
    for key, value in options.items():
        if key == "seed":
            # The run's seed is kinex-sim's own: what a generated plan derived from its seed no longer holds.
            spec.update(seed=value, seed_from_run=True)
        elif key == "config":
            spec["configuration"] = value
        elif key in scene_options:
            spec.setdefault("scene", {})[key] = value
        else:
            launch[key] = value
    if launch.get("execution_mode") == "realtime":
        spec["max_steps"] = None  # a realtime world has no step budget
    return spec
