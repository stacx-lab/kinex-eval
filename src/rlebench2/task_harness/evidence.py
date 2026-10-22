"""Validate native identity without trusting agent output or partial progress."""

import hashlib
import json
import math
import re
import struct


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


def validate_behavior_scene(observation):
    """Reject cropped BEHAVIOR scenes before invoking an agent."""
    scene = observation.get("initialization", {}).get("scene_loading", {})
    expected = scene.get("expected_floor_names")
    loaded = scene.get("loaded_floor_names")
    objects = (observation.get("initial_state", {}).get("state", {}).get("0", {})
               .get("registry", {}).get("object_registry", {}))
    if (scene.get("schema") != "roboenv/behavior-scene-loading/1"
            or "load_room_instances" not in scene or scene["load_room_instances"] is not None
            or not isinstance(scene.get("template_file"), str) or not scene["template_file"]
            or not re.fullmatch(r"[a-f0-9]{64}", scene.get("template_sha256", ""))
            or not isinstance(expected, list) or not expected
            or not isinstance(loaded, list)
            or any(not isinstance(name, str) or not name for name in expected + loaded)
            or len(set(expected)) != len(expected) or len(set(loaded)) != len(loaded)
            or not set(expected) <= set(loaded) or not set(loaded) <= objects.keys()
            or scene.get("missing_floor_names") != []):
        raise ValueError("BEHAVIOR full-scene floor evidence is missing or incomplete")


def validate_simple_initialization(observation, spec):
    """SIMPLE records the post-stabilization MuJoCo integration state directly."""
    kwargs = spec["task"]["backend_kwargs"]
    init = observation.get("initialization", {})
    expected = {key: kwargs[key] for key in
                ("env_id", "sim_mode", "dr_level", "arm_gravity_compensation")}
    expected.update(seed=spec["seed"], control_protocol="simple-g1-metric-wbc/4")
    if (observation.get("schema") != "roboenv/simple-record/3"
            or observation.get("execution_mode") != "stepped"
            or observation.get("budget") != {"used": 0, "max": spec["max_steps"], "unit": "action_frames"}
            or any(init.get(key) != value for key, value in expected.items())):
        raise ValueError("SIMPLE initialization differs from the requested protocol")
    state = observation.get("state")
    if (not isinstance(state, list) or not state
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in state)
            or hashlib.sha256(struct.pack(f"<{len(state)}d", *state)).hexdigest()
            != init.get("loaded_state_sha256")):
        raise ValueError("SIMPLE initial state checksum is invalid")
    if any(not re.fullmatch(r"[a-f0-9]{64}", init.get(key, "")) for key in
           ("source_lock_sha256", "facts_sha256", "asset_pin_sha256")):
        raise ValueError("SIMPLE initialization is missing source or asset identities")
    return init


def validate_initialization(observation, spec):
    task = spec["task"]
    backend, seed, kwargs = task["id"].split("/", 1)[0], spec["seed"], task["backend_kwargs"]
    if backend == "isaaclab":
        return validate_t2_initialization(observation, spec)
    if backend == "simple" and (
            observation.get("task") != task["id"] or observation.get("seed") != seed
            or observation.get("budget") != {"used": 0, "max": spec["max_steps"], "unit": "action_frames"}
            or observation.get("submitted") is not False):
        raise ValueError("Native initialization task, seed or budget differs from the protocol")
    if backend == "simple":
        return validate_simple_initialization(observation, spec)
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
        validate_behavior_scene(observation)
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


def validate_t2_initialization(observation, spec):
    """Realtime may already have advanced; validate the retained reset snapshot."""
    task = spec["task"]
    kwargs = task["backend_kwargs"]
    init = observation.get("initialization", {})
    initial = observation.get("initial_state", {})
    expected = {"requested_seed": spec["seed"], "effective_seed": spec["seed"],
                "task_name": kwargs["task_name"], "control_protocol": "booster-t2-palm-wbc/1",
                "control_interval_s": 0.02, "physics_interval_s": 0.005,
                "initialization_frames": 100}
    if (observation.get("schema") != "roboenv/booster-t2-record/1"
            or observation.get("backend") != "isaaclab"
            or observation.get("task") != task["id"] or observation.get("seed") != spec["seed"]
            or observation.get("task_definition") != kwargs["task_spec"]
            or observation.get("execution_mode") != task["execution_mode"]
            or observation.get("stop_on_success") is not True
            or observation.get("budget", {}).get("max") != spec["max_steps"]
            or observation.get("budget", {}).get("unit") != "action_frames"
            or any(init.get(k) != v for k, v in expected.items())
            or initial.get("steps") != 0 or initial.get("fallen") is not False
            or state_hash(initial) != init.get("loaded_state_sha256")
            or state_hash(kwargs["task_spec"]) != init.get("task_sha256")
            or not observation.get("sources")
            or state_hash(observation["sources"]) != init.get("sources_sha256")):
        raise ValueError("T2 initialization differs from the requested protocol")
    for key in ("loaded_state_sha256", "task_sha256", "sources_sha256", "asset_sha256", "policy_sha256"):
        if not re.fullmatch(r"[a-f0-9]{64}", init.get(key, "")):
            raise ValueError("Missing T2 source, asset or initial-state identity")
    return init
