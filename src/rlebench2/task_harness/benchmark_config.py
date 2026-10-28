"""Explicit budgets and initialization selectors for native device families."""

import math
import re
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import yaml

from .backends import BACKENDS


@dataclass(frozen=True)
class Protocol:
    episodes: int
    seeds: tuple[int, ...]
    safety_timeout_sec: int
    task_step_limits: dict[str, int] = field(default_factory=dict)
    task_seeds: dict[str, list[int]] = field(default_factory=dict)
    instruction_overrides: tuple[str, ...] = ()
    instruction_bindings: dict[str, dict[str, str]] = field(default_factory=dict)
    activity_instance_ids: tuple[int, ...] = ()
    initial_state_indices: tuple[int, ...] = ()
    version: str = "episodic-learning-v1"
    previous_episode_feedback: bool = False
    memory_retention: str = "retain"

    def __post_init__(self):
        if type(self.episodes) is not int or self.episodes < 1:
            raise ValueError("episodes must be a positive integer")
        if not isinstance(self.task_seeds, dict) or any(
            not isinstance(task, str) or not task or not isinstance(values, list)
            for task, values in self.task_seeds.items()
        ):
            raise ValueError("task_seeds must map native task IDs to seed lists")
        selectors = [self.seeds, *self.task_seeds.values()]
        selectors.extend(values for values in (self.activity_instance_ids, self.initial_state_indices) if values)
        for values in selectors:
            if (len(values) != self.episodes or len(set(values)) != self.episodes
                    or any(type(v) is not int or v < 0 for v in values)):
                raise ValueError("Provide one distinct nonnegative selector per episode")
        if (type(self.safety_timeout_sec) not in (int, float)
                or not math.isfinite(self.safety_timeout_sec) or self.safety_timeout_sec <= 0):
            raise ValueError("safety_timeout_sec must be positive and finite")
        if not isinstance(self.task_step_limits, dict) or any(
            not isinstance(k, str) or type(v) is not int or v <= 0
            for k, v in self.task_step_limits.items()
        ):
            raise ValueError("task_step_limits must map native task IDs to positive frame counts")
        if (any(not isinstance(v, str) or not v for v in self.instruction_overrides)
                or len(set(self.instruction_overrides)) != len(self.instruction_overrides)):
            raise ValueError("instruction_overrides must contain distinct task IDs")
        if not isinstance(self.instruction_bindings, dict) or any(
            not isinstance(task, str) or not task or not isinstance(bindings, dict) or not bindings
            or any(not isinstance(name, str) or not name.isidentifier()
                   or not isinstance(path, str) or not all(k.isidentifier() for k in path.split("."))
                   for name, path in bindings.items())
            for task, bindings in self.instruction_bindings.items()
        ):
            raise ValueError("instruction_bindings must map task IDs to public context fields")
        if self.version not in {"episodic-learning-v1", "episodic-learning-v2"}:
            raise ValueError("Unknown learning protocol version")
        if type(self.previous_episode_feedback) is not bool or self.memory_retention not in {"retain", "reset"}:
            raise ValueError("Invalid episode feedback or memory retention policy")
        if self.version == "episodic-learning-v1" and (
                self.previous_episode_feedback or self.memory_retention != "retain"):
            raise ValueError("Feedback and memory reset require episodic-learning-v2")


@dataclass(frozen=True)
class Benchmark:
    name: str
    version: str
    backend: str
    selection: str | list[str]
    protocol: Protocol
    environment: dict
    provider: str = "roboenv"
    extension: dict | None = None

    @classmethod
    def load(cls, path, backend=None):
        return cls.from_dict(yaml.safe_load(Path(path).read_text()), backend)

    @classmethod
    def from_dict(cls, data, backend=None):
        if not isinstance(data, dict) or set(data) - {"provider", "extension"} != {
            "name", "version", "backend", "selection", "protocol", "environment"
        }:
            raise ValueError("Invalid benchmark fields")
        data = dict(data)
        provider = data.get("provider", "roboenv")
        if provider not in {"roboenv", "robobridge", "rosbridge"}:
            raise ValueError("Unknown simulator provider")
        if data.get("extension") is not None:
            if provider != "rosbridge":
                raise ValueError("Workspace extensions require the rosbridge provider")
            from rlebench2.extensions import load
            load(data["extension"])
        if provider in {"robobridge", "rosbridge"} and data["backend"] not in {"libero", "robotwin", "robodojo", "robotwin-plus"}:
            raise ValueError(f"Unsupported {provider} backend")
        if data["backend"] == "robotwin-plus" and provider != "rosbridge":
            raise ValueError("RoboTwin Plus requires the rosbridge provider")
        backend = backend or data["backend"]
        if (not re.fullmatch(r"[a-z][a-z0-9-]*", data["name"])
                or data["backend"] != backend or backend not in BACKENDS):
            raise ValueError("Invalid benchmark name or backend")
        raw = dict(data["protocol"])
        for name in ("seeds", "activity_instance_ids", "initial_state_indices", "instruction_overrides"):
            raw[name] = tuple(raw.get(name, ()))
        data["protocol"] = Protocol(**raw)
        for name in ("activity_instance_ids", "initial_state_indices"):
            if bool(raw[name]) != (BACKENDS[backend].selector == name):
                raise ValueError(f"Backend {backend} requires its explicit initialization selector: {name}")
        if backend == "libero" and data["protocol"].version == "episodic-learning-v2" and data["version"] == "0.2.0":
            raise ValueError("The new learning protocol requires a new benchmark version")
        env = data["environment"]
        if (not isinstance(env, dict) or set(env) - {"recording", "port", "required_recording_views"} != {"realtime", "max_steps", "stop_on_success"}
                or type(env["realtime"]) is not bool or env["stop_on_success"] is not True):
            raise ValueError("Use an explicit execution mode and native stop-on-success")
        if env["realtime"]:
            if provider != "roboenv" or backend != "isaaclab":
                raise ValueError("Realtime benchmark evidence is currently supported for Isaac Lab")
            if env["max_steps"] is not None or data["protocol"].task_step_limits:
                raise ValueError("Realtime uses the wall-clock timeout, without a native frame limit")
        if "port" in env and (type(env["port"]) is not int or not 1 <= env["port"] <= 65535):
            raise ValueError("environment.port must be between 1 and 65535")
        if type(env.get("recording", False)) is not bool:
            raise ValueError("environment.recording must be a boolean")
        views = env.get("required_recording_views", [])
        if (not isinstance(views, list) or any(not isinstance(v, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", v)
                                               for v in views) or len(set(views)) != len(views)
                or views and not env.get("recording")):
            raise ValueError("required_recording_views needs distinct view names and enabled recording")
        for limit in (env["max_steps"], *data["protocol"].task_step_limits.values()):
            if limit is None and provider == "roboenv" and (backend == "libero" or env["realtime"]):
                continue
            if type(limit) is not int or limit <= (5 if backend == "libero" and provider == "roboenv" else 0):
                raise ValueError("Native step limit must exceed the backend's initialization frames")
        selection = data["selection"]
        if selection != "all" and (not isinstance(selection, list)
                                   or any(not isinstance(v, str) for v in selection)):
            raise ValueError("selection must be all or a task ID list")
        return cls(**data).with_provider()

    def with_provider(self, provider=None):
        provider = provider or self.provider
        if provider == self.provider and provider != "rosbridge":
            return self
        if (provider != "rosbridge" or self.provider not in {"roboenv", "rosbridge"}
                or self.backend not in {"libero", "robotwin", "robodojo", "robotwin-plus"}):
            raise ValueError("Selected backend does not support the requested provider")
        if self.environment["realtime"]:
            raise ValueError("rosbridge benchmarks require stepped execution")
        if self.backend == "libero" and any(self.protocol.initial_state_indices):
            raise ValueError("rosbridge currently supports LIBERO initial-state index 0 only")
        return replace(self, provider=provider)

    def as_dict(self):
        value = asdict(self)
        if self.extension is None:
            value.pop("extension")
        if self.provider == "roboenv":
            value.pop("provider")
        for key in ("seeds", "activity_instance_ids", "initial_state_indices", "instruction_overrides"):
            value["protocol"][key] = list(value["protocol"][key])
        for key in ("activity_instance_ids", "initial_state_indices", "task_step_limits", "task_seeds", "instruction_overrides",
                    "instruction_bindings"):
            if not value["protocol"][key]:
                value["protocol"].pop(key)
        if self.protocol.version == "episodic-learning-v1":
            for key in ("version", "previous_episode_feedback", "memory_retention"):
                value["protocol"].pop(key)
        return value

    def episode(self, task, index):
        kwargs = {**task["backend_kwargs"], **self.environment}
        realtime = kwargs.pop("realtime")
        kwargs.pop("recording", None)
        kwargs.pop("required_recording_views", None)
        kwargs.pop("port", None)
        stop_on_success = kwargs.pop("stop_on_success")
        kwargs["max_steps"] = self.protocol.task_step_limits.get(task["id"], kwargs["max_steps"])
        backend = BACKENDS[self.backend]
        if backend.selector:
            kwargs[backend.task_selector] = getattr(self.protocol, backend.selector)[index]
        if self.provider == "robobridge":
            from robobridge.tasks import validate

            return validate({**task, "seed": self.protocol.task_seeds.get(task["id"], self.protocol.seeds)[index],
                             "backend_kwargs": kwargs})
        return {**task, "execution_mode": "realtime" if realtime else "stepped", "stop_on_success": stop_on_success,
                "seed": self.protocol.task_seeds.get(task["id"], self.protocol.seeds)[index],
                "backend_kwargs": kwargs}
