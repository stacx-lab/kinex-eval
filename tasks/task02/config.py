"""Benchmark settings are separate from RoboEnv's per-world task YAML."""

import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Protocol:
    episodes: int = 3
    seeds: tuple[int, ...] = (0, 1, 2)
    safety_timeout_sec: int = 28800
    initial_state_indices: tuple[int, ...] = (0, 1, 2)
    version: str = "episodic-learning-v1"
    previous_episode_feedback: bool = False
    memory_retention: str = "retain"

    def __post_init__(self):
        if self.version not in {"episodic-learning-v1", "episodic-learning-v2"}:
            raise ValueError("Unknown learning protocol version")
        if type(self.previous_episode_feedback) is not bool:
            raise ValueError("previous_episode_feedback must be boolean")
        if self.memory_retention not in {"retain", "reset"}:
            raise ValueError("memory_retention must be retain or reset")
        if self.version == "episodic-learning-v1" and (
                self.previous_episode_feedback or self.memory_retention != "retain"):
            raise ValueError("Feedback and memory reset require episodic-learning-v2")
        if type(self.episodes) is not int or self.episodes <= 0:
            raise ValueError("episodes must be a positive integer")
        if len(self.seeds) != self.episodes or any(type(s) is not int or s < 0 for s in self.seeds):
            raise ValueError("Provide exactly one nonnegative seed per episode")
        if (len(self.initial_state_indices) != self.episodes
                or any(type(i) is not int or i < 0 for i in self.initial_state_indices)
                or len(set(self.initial_state_indices)) != self.episodes):
            raise ValueError("Provide one distinct official initial-state index per episode")
        if len(set(self.seeds)) != len(self.seeds):
            raise ValueError("This protocol requires different seeds across episodes")
        if (type(self.safety_timeout_sec) not in (int, float)
                or not math.isfinite(self.safety_timeout_sec) or self.safety_timeout_sec <= 0):
            raise ValueError("safety_timeout_sec must be positive and finite")


@dataclass(frozen=True)
class Benchmark:
    name: str
    version: str
    backend: str
    selection: str | list[str]
    protocol: Protocol
    environment: dict

    @classmethod
    def load(cls, path):
        data = yaml.safe_load(Path(path).read_text())
        if not isinstance(data, dict) or set(data) != {
            "name", "version", "backend", "selection", "protocol", "environment"
        }:
            raise ValueError("Expected name, version, backend, selection, protocol, environment")
        if not re.fullmatch(r"[a-z][a-z0-9-]*", data["name"]):
            raise ValueError("Invalid benchmark name")
        raw = dict(data["protocol"])
        raw["seeds"] = tuple(raw.get("seeds", range(raw.get("episodes", 3))))
        if not isinstance(raw.get("initial_state_indices"), list):
            raise ValueError("Provide an explicit initial_state_indices list")
        raw["initial_state_indices"] = tuple(raw["initial_state_indices"])
        data["protocol"] = Protocol(**raw)
        if data["protocol"].version == "episodic-learning-v2" and data["version"] == "0.2.0":
            raise ValueError("The new learning protocol requires a new benchmark version")
        env = data["environment"]
        if not isinstance(env, dict) or env.get("realtime") is not False:
            raise ValueError("The v1 protocol requires synchronous simulation")
        if "max_steps" not in env or (env["max_steps"] is not None and (
                type(env["max_steps"]) is not int or env["max_steps"] <= 5)):
            raise ValueError("max_steps must be null or an integer exceeding initialization frames")
        if data["backend"] != "libero":
            raise ValueError("This family requires the LIBERO backend")
        if env.get("stop_on_success") is not True:
            raise ValueError("The v1 protocol stops on success")
        selection = data["selection"]
        if selection != "all" and (
            not isinstance(selection, list) or not selection
            or any(not isinstance(item, str) for item in selection)
        ):
            raise ValueError("selection must be all or a nonempty task ID list")
        return cls(**data)

    def as_dict(self):
        data = asdict(self)
        data["protocol"]["seeds"] = list(self.protocol.seeds)
        data["protocol"]["initial_state_indices"] = list(self.protocol.initial_state_indices)
        if self.protocol.version == "episodic-learning-v1":
            for key in ("version", "previous_episode_feedback", "memory_retention"):
                data["protocol"].pop(key)
        return data
