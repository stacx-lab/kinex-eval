"""HandsOn's candidate stream and the policy boundary of a Kinex-Sim launch."""

import hashlib
import json
from pathlib import Path

from kinex_eval.io import read_json, write_json

PROTOCOL = "handson-eval-v1"
TRACKS = {"zero_shot": (10, 10), "multi_task": (100, 50), "single_task": (100, 0)}
# Only the owner container mounts the current attempt's directory. A failed reset
# precedes the health check, so Harbor cannot collect it through the verifier.
OWNER = Path("/run/handson-attempt")


def workspace_configuration(options):
    """Use basic by default. Only an explicit restricted run filters the public profiles."""
    name = options.get("config", "basic")
    if set(options) - {"config"} or name not in ("default", "basic", "v14", "restricted"):
        raise ValueError("HandsOn only accepts --sim-config default, basic, v14 or restricted as simulator overrides")
    return "basic" if name == "default" else name


def validate_protocol(protocol):
    settings = protocol.evaluation
    if not isinstance(settings, dict):
        raise ValueError("HandsOn requires track settings")
    track = settings.get("track")
    calls = settings.get("max_model_calls_per_trial")
    if (not isinstance(track, str) or track not in TRACKS or (protocol.episodes, settings.get("transfer_trials")) != TRACKS[track]
            or type(settings.get("transfer_trials")) is not int
            or set(settings) - {"track", "transfer_trials", "max_model_calls_per_trial"}
            or (track == "zero_shot" or calls is not None) and (type(calls) is not int or calls <= 0)
            or protocol.seeds or protocol.task_seeds or protocol.previous_episode_feedback
            or protocol.memory_retention != "reset" or protocol.instruction_source != "native"):
        raise ValueError("HandsOn requires the track's trial counts, ordered candidates, independent native "
                         "instructions and a positive model-call limit for zero_shot")


def plan(protocol, task_id):
    native = task_id.removeprefix("handson/").replace("-", "_")
    transfer = native.startswith("eval_")
    trials = protocol.evaluation["transfer_trials"] if transfer else protocol.episodes
    return {"protocol": PROTOCOL, "track": protocol.evaluation["track"], "task": native,
            "suite": "transfer" if transfer else "core", "trials": trials, "max_candidates": 2 * trials}


def public_seed(task, candidate):
    """Recompute upstream leaderboard.public_seed independently for owner verification."""
    payload = json.dumps([PROTOCOL, "public", task, candidate], separators=(",", ":"))
    return int.from_bytes(hashlib.sha256(payload.encode()).digest()[:4], "big") & 0x7fffffff


def candidate_spec(spec, candidate):
    evaluation = spec["evaluation"]
    if type(candidate) is not int or not 0 <= candidate < evaluation["max_candidates"]:
        raise ValueError("HandsOn candidate outside the task's budget")
    return {**spec, "seed": candidate, "evaluation": {
        **evaluation, "candidate": candidate, "seed": public_seed(spec["native_task"], candidate)}}


def select_candidate(config):
    spec, = config["episodes"]
    request = read_json(OWNER / "request.json")
    if request["task"] != spec["native_task"]:
        raise ValueError("HandsOn candidate belongs to another task")
    config["episodes"] = [candidate_spec(spec, request["candidate"])]


def record_launch_error(spec, error):
    # kinex_sim.runs.api.launch propagates the world's launch-failure.json
    # through the supervisor. Never classify a traceback or an agent log.
    message = str(error)
    prefix = f"WorkerError: native ResetRejected: upstream rejects the reset of {spec['native_task']} seed {spec['seed']} ("
    write_json(OWNER / "launch-error.json", {"evaluation": spec["evaluation"], "error": message,
                                           "reset_rejected": message.startswith(prefix)})


def policy_profile(profile):
    """Restrict both the workspace and its signed DDS permissions to policy observations."""
    name, operations = profile["name"], profile["operations"]
    if name == "world":
        allowed = {"now", "wait", "stop"}
    elif name in ("left_hand", "right_hand"):
        allowed = {"joint_state", "joint_target", "stop"}
    elif name in ("left_arm", "right_arm"):
        allowed = {"pose_state", "pose_target", "stop"}
        operations["pose_state"]["description"] = (
            f"Measured palm pose in {name}/base. Use this instead of arm link TF, which is unavailable.")
    elif name in ("head_camera", "left_camera", "right_camera"):
        allowed = {"image"}
        # Even the drawn camera mount would reveal the candidate among the public seeds.
        profile["frames"]["base"].update(translation_m="???", rotation_xyzw="???")
        profile["color"] = {key: profile["color"][key] for key in ("width", "height", "fps")}
    else:
        raise ValueError(f"Unexpected HandsOn device {name}")
    profile["operations"] = {key: op for key, op in operations.items() if key in allowed}
