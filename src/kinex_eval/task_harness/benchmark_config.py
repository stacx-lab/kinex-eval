"""Explicit seeds and native control budgets for kinex-sim families."""

import math
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import yaml

from . import handson
from .backends import BACKENDS


@dataclass(frozen=True)
class Protocol:
    episodes: int
    seeds: tuple[int, ...]
    safety_timeout_sec: int
    task_seeds: dict[str, list[int]] = field(default_factory=dict)
    instruction_overrides: tuple[str, ...] = ()
    instruction_bindings: dict[str, dict[str, str]] = field(default_factory=dict)
    version: str = "episodic-learning-v1"
    previous_episode_feedback: bool = False
    memory_retention: str = "retain"
    # catalog (the reviewed goals), native, native_detailed, or launch: each run chooses catalog or native
    # (kinex-eval run --instructions), with the reviewed goals' bindings and overrides for catalog.
    instruction_source: str = "catalog"
    evaluation: dict = field(default_factory=dict)

    def __post_init__(self):
        if type(self.episodes) is not int or self.episodes < 1:
            raise ValueError("episodes must be a positive integer")
        if not isinstance(self.task_seeds, dict) or any(
            not isinstance(task, str) or not task or not isinstance(values, list)
            for task, values in self.task_seeds.items()
        ):
            raise ValueError("task_seeds must map native task IDs to seed lists")
        for values in (self.seeds, *self.task_seeds.values()):
            # RoboDojo uses one layout seed. HandsOn chooses candidates at launch.
            expected = len(values) if self.version in {"robodojo-v1", handson.PROTOCOL} else self.episodes
            if (len(values) != expected or len(set(values)) != len(values)
                    or any(type(v) is not int or v < 0 for v in values)):
                raise ValueError("Provide one distinct nonnegative seed per episode")
        if (type(self.safety_timeout_sec) not in (int, float)
                or not math.isfinite(self.safety_timeout_sec) or self.safety_timeout_sec <= 0):
            raise ValueError("safety_timeout_sec must be positive and finite")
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
        if self.version not in {"episodic-learning-v1", "episodic-learning-v2", "robodojo-v1",
                                "independent-evaluation-v1", handson.PROTOCOL}:
            raise ValueError("Unknown learning protocol version")
        if type(self.previous_episode_feedback) is not bool or self.memory_retention not in {"retain", "reset"}:
            raise ValueError("Invalid episode feedback or memory retention policy")
        if self.version == "episodic-learning-v1" and (
                self.previous_episode_feedback or self.memory_retention != "retain"):
            raise ValueError("Feedback and memory reset require episodic-learning-v2")
        if self.version == "independent-evaluation-v1" and (
                self.previous_episode_feedback or self.memory_retention != "reset"):
            raise ValueError("Independent evaluation requires reset memory and no episode feedback")
        if self.instruction_source not in {"catalog", "native", "native_detailed", "launch"}:
            raise ValueError("Unknown instruction_source")
        if self.instruction_source == "launch" and self.version == "robodojo-v1":
            raise ValueError("The RoboDojo protocol fixes its instruction source")
        if self.instruction_source == "native_detailed" and self.version != "robodojo-v1":
            raise ValueError("Native detailed instructions require the RoboDojo protocol")
        if self.instruction_source == "native" and (self.instruction_overrides or self.instruction_bindings):
            raise ValueError("Native instructions cannot use catalog overrides or bindings")
        if self.version == "robodojo-v1":
            from .robodojo import validate_protocol

            validate_protocol(self)
        elif self.version == handson.PROTOCOL:
            handson.validate_protocol(self)
        elif self.evaluation:
            raise ValueError("evaluation settings require RoboDojo or HandsOn")


@dataclass(frozen=True)
class Benchmark:
    name: str
    version: str
    backend: str
    selection: str | list[str]
    protocol: Protocol
    environment: dict
    # An optional runtime extension (kinex_eval.extensions); None for ordinary families.
    extension: dict | None = None

    @classmethod
    def load(cls, path, backend=None):
        return cls.from_dict(yaml.safe_load(Path(path).read_text()), backend)

    @classmethod
    def from_dict(cls, data, backend=None):
        if not isinstance(data, dict) or set(data) - {"extension"} != {
            "name", "version", "backend", "selection", "protocol", "environment"
        }:
            raise ValueError("Invalid benchmark fields")
        data = dict(data)
        if data.get("extension") is not None:
            from kinex_eval.extensions import load

            load(data["extension"])
        backend = backend or data["backend"]
        if (not re.fullmatch(r"[a-z][a-z0-9-]*", data["name"])
                or data["backend"] != backend or backend not in BACKENDS):
            raise ValueError("Invalid benchmark name or backend")
        raw = dict(data["protocol"])
        unknown = sorted(set(raw) - {item.name for item in fields(Protocol)})
        if unknown:
            raise ValueError(f"Unknown protocol fields: {', '.join(unknown)}")
        for name in ("seeds", "instruction_overrides"):
            raw[name] = tuple(raw.get(name, ()))
        data["protocol"] = Protocol(**raw)
        env = data["environment"]
        # Step limits are kinex-sim's: each catalog task's max_steps, upstream's evaluation horizon.
        if (not isinstance(env, dict) or set(env) - {"recording", "required_recording_views", "scene", "configuration",
                                                     "hold_to_step_limit", "announce_stop_on_success", "closed_book",
                                                     "extra_steps", "supplement"}
                != {"stop_on_success"} or env["stop_on_success"] is not True):
            raise ValueError("Use native stop-on-success; kinex-sim's catalog supplies the step limits")
        # The steps kinex-sim adds to the catalog's limit in a scene that changes on the way.
        if "extra_steps" in env and (type(env["extra_steps"]) is not int or env["extra_steps"] < 1):
            raise ValueError("environment.extra_steps must be a positive integer")
        # A paragraph after the goal, whichever instructions a run chooses.
        if "supplement" in env and (not isinstance(env["supplement"], str) or not env["supplement"].strip()
                                    or any(c in env["supplement"] for c in "{}<>\n\r")):
            raise ValueError("environment.supplement must be one line of plain text")
        # The episode prompt states the stepped clock and the stop on success (a family's choice; see generation).
        if type(env.get("announce_stop_on_success", False)) is not bool or (
                env.get("announce_stop_on_success") and env.get("hold_to_step_limit")):
            raise ValueError("environment.announce_stop_on_success is a boolean of a family that does not hold")
        # The agent reaches its model provider alone and has no web tools (a family's choice; see generation).
        if type(env.get("closed_book", False)) is not bool:
            raise ValueError("environment.closed_book must be a boolean")
        if type(env.get("hold_to_step_limit", False)) is not bool:
            raise ValueError("environment.hold_to_step_limit must be a boolean")
        if (backend == "handson") != (data["protocol"].version == handson.PROTOCOL):
            raise ValueError("HandsOn requires handson-eval-v1")
        if backend == "handson" and not env.get("hold_to_step_limit"):
            raise ValueError("HandsOn requires the full native horizon")
        if "configuration" in env and (not isinstance(env["configuration"], str) or not env["configuration"].strip()):
            raise ValueError("environment.configuration must name a kinex-sim configuration")
        if "scene" in env:
            scene = env["scene"]
            if backend in {"robotwin", "robotwin-plus"}:
                # kinex-sim knows the changes on the way, and which of them each scene has.
                if (not isinstance(scene, dict) or set(scene) != {"event"} or not isinstance(scene["event"], str)
                        or not scene["event"] or "extra_steps" not in env):
                    raise ValueError("A RoboTwin environment.scene names its event, whose steps extra_steps adds")
            elif (backend != "robocasa" or not isinstance(scene, dict) or set(scene) != {"split"}
                    or scene["split"] not in {"pretrain", "target", "all"}):
                raise ValueError("environment.scene requires an explicit RoboCasa split")
        if (backend == "robocasa" and data["protocol"].version == "independent-evaluation-v1"
                and "scene" not in env):
            raise ValueError("Independent RoboCasa evaluation requires an explicit scene split")
        if type(env.get("recording", False)) is not bool:
            raise ValueError("environment.recording must be a boolean")
        views = env.get("required_recording_views", [])
        if (not isinstance(views, list) or any(not isinstance(v, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", v)
                                               for v in views) or len(set(views)) != len(views)
                or views and not env.get("recording")):
            raise ValueError("required_recording_views needs distinct view names and enabled recording")
        selection = data["selection"]
        if selection != "all" and (not isinstance(selection, list)
                                   or any(not isinstance(v, str) for v in selection)):
            raise ValueError("selection must be all or a task ID list")
        return cls(**data)

    def as_dict(self):
        value = asdict(self)
        for key in ("seeds", "instruction_overrides"):
            value["protocol"][key] = list(value["protocol"][key])
        for key in ("task_seeds", "instruction_overrides", "instruction_bindings", "evaluation"):
            if not value["protocol"][key]:
                value["protocol"].pop(key)
        if self.protocol.version == "episodic-learning-v1":
            for key in ("version", "previous_episode_feedback", "memory_retention"):
                value["protocol"].pop(key)
        if self.protocol.instruction_source == "catalog":
            value["protocol"].pop("instruction_source")
        if self.extension is None:
            value.pop("extension")
        return value

    def seeds(self, task_id):
        return self.protocol.task_seeds.get(task_id, self.protocol.seeds)

