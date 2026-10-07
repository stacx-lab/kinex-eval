"""Validate native identity without trusting agent output or partial progress."""

import hashlib
import json
import re


def validate_libero_initialization(initialization, spec):
    kwargs = spec["task"]["backend_kwargs"]
    expected = {"suite": kwargs["suite_name"], "task_id": kwargs["task_id"],
                "init_state_index": kwargs["init_state_index"], "seed": spec["seed"],
                "task_order_index": 0, "control_frequency_hz": 20, "max_steps": spec["max_steps"],
                "controller": "JOINT_POSITION/set_qpos", "initialization_frames": 5}
    if any(initialization.get(key) != value for key, value in expected.items()):
        raise ValueError("Official LIBERO initialization differs from the protocol")
    if any(not isinstance(initialization.get(key), str)
           or not re.fullmatch(r"[a-f0-9]{64}", initialization[key])
           for key in ("bddl_sha256", "init_state_sha256", "loaded_state_sha256")):
        raise ValueError("Missing native initialization hashes")
    return initialization


def state_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def validate_initialization(observation, spec):
    task = spec["task"]
    backend, seed, kwargs = task["id"].split("/", 1)[0], spec["seed"], task["backend_kwargs"]
    if (observation.get("schema") != "roboenv/native-device-episode/1"
            or observation.get("backend") != backend or observation.get("task") != task["id"]
            or observation.get("seed") != seed
            or observation.get("budget", {}).get("max") != spec["max_steps"]):
        raise ValueError("Native task, seed or frame limit differs from the protocol")
    environment = observation.get("environment", {})
    if any(environment.get(k) != v for k, v in kwargs.items() if k != "stop_on_success"):
        raise ValueError("Native environment differs from the requested configuration")
    init = observation.get("initialization", {})
    if init.get("requested_seed") != seed:
        raise ValueError("Native requested seed differs from the protocol")
    if backend == "robotwin":
        if (init.get("effective_seed") != seed or init.get("attempts") != [{"seed": seed, "attempt": 0, "success": True}]
                or init.get("seed_substitution_allowed") is not False
                or init.get("task_config") != "demo_clean"):
            raise ValueError("RoboTwin substituted the seed or task configuration")
        key = "loaded_state_sha256"
    elif backend == "robodojo":
        layouts = init.get("layout_ids", [])
        if (not isinstance(layouts, list) or not layouts
                or any(type(v) is not int for v in layouts)
                or len(set(layouts)) != len(layouts)
                or init.get("effective_layout") != layouts[seed % len(layouts)]
                or init.get("layout_config") != kwargs["env_cfg_type"]
                or init.get("mode") != "native_saved_layout"):
            raise ValueError("RoboDojo saved layout differs from the requested selector")
        key = "state_sha256"
    elif backend == "behavior":
        if (init.get("activity") != kwargs["activity_name"]
                or init.get("scene_model") != kwargs["scene_model"]
                or init.get("activity_instance_id") != kwargs["activity_instance_id"]
                or init.get("seed_selects_instance") is not False
                or init.get("grasping_mode") != "physical"
                or init.get("instance", {}).get("split") != "train"
                or not re.fullmatch(r"[a-f0-9]{64}", init.get("instance", {}).get("sha256", ""))):
            raise ValueError("BEHAVIOR native instance differs from the protocol")
        key = "loaded_state_sha256"
    else:
        raise ValueError("Unsupported native backend")
    state = observation.get("initial_state", {})
    actual_hash = (hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
                   if backend == "robotwin" else state_hash(state.get("state")))
    if (not re.fullmatch(r"[a-f0-9]{64}", init.get(key, ""))
            or actual_hash != init[key]
            or (backend != "robotwin" and state.get("sha256") != actual_hash)):
        raise ValueError("Native initial state checksum is invalid")
    return init
