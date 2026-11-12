"""Owner-side episode lifecycle. Never accepts task parameters from an agent."""

import argparse
import json
import os
import shutil
import signal
import socketserver
import threading
from pathlib import Path

import yaml

from rlebench2.io import read_json, write_json

from .backends import BACKENDS
from .evidence import validate_initialization, validate_libero_initialization
from .instructions import resolve_instruction


def launch(*args, **kwargs):
    from roboenv.environment import launch as native_launch

    return native_launch(*args, **kwargs)


def Client(*args, **kwargs):
    from roboenv.client import Client as NativeClient

    return NativeClient(*args, **kwargs)


def export_documentation(*args, **kwargs):
    from roboenv.devices.documentation import export_documentation as export

    return export(*args, **kwargs)


def export_device_resources(robot, devices, directory):
    """Copy only provider-declared portable device resources, never owner state."""
    from roboenv.devices.export import driver_resources

    for device in devices:
        source = Path(robot) / "devices" / device["name"]
        if not (source / "driver-resources.json").exists():
            continue
        for relative in driver_resources(source):
            target = Path(directory) / "device-resources" / device["name"] / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / relative, target)


class Coordinator:
    def __init__(self, config, root):
        self.config = config
        self.root = Path(root)
        self.private = self.root / "private"
        self.public = self.root / "public"
        self.private.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.private.chmod(0o700)
        self.public.mkdir(parents=True, exist_ok=True)
        self.index = 0
        self.running = None
        self.records = []
        self.initializations = []

    def start_next(self):
        if self.index == len(self.config["episodes"]):
            return
        if self.running is not None:
            raise RuntimeError("Previous environment is still owned")
        if self.config.get("provider") == "rosbridge":
            from .ros_runtime import start

            return start(self)
        if self.config.get("provider") == "robobridge":
            from .bridge_runtime import start

            return start(self)
        spec = self.config["episodes"][self.index]
        backend = spec["task"]["id"].split("/", 1)[0]
        options = {"recording": {}} if self.config.get("recording", False) else {}
        running = launch(
            spec["yaml"], catalog=self.config["catalog"],
            interpreter=self.config["interpreter"], runtime_root=self.config["runtime_root"],
            run_dir=self.private / "runs", host="0.0.0.0", port=self.config.get("port", 8123),
            advertise_host=self.config.get("advertise_host", "sim"), allow_stop=True,
            python_path=self.config.get("python_path", []),
            timeout=BACKENDS[backend].startup_timeout_s,
            **options,
        )
        self.running = running
        owner = Client(running.record["socket"], session=running.record["session"], generation=0)
        try:
            status = owner.request("simulation.status")
            if not status["capabilities"]["bounded_episodes"]:
                raise RuntimeError("RoboEnv runtime does not enforce bounded episodes")
            if status["budget"]["max"] != spec["max_steps"]:
                raise RuntimeError("RoboEnv step limit differs from the benchmark")
            initialization = None
            if BACKENDS[backend].evidence != "mujoco":
                # Retain native initialization independently of spectator recording.
                path = Path(running.record["directory"]) / "evidence/native-initialization.json"
                observation = owner.request("observe")
                write_json(path, observation)
                initialization = validate_initialization(observation, spec)
            elif backend == "libero":
                initialization = validate_libero_initialization(owner.request("observe")["initialization"], spec)
            if backend == "robodojo":
                previous = {item["effective_layout"] for item in self.initializations}
                if initialization["effective_layout"] in previous:
                    raise ValueError("RoboDojo reused a saved layout across learning episodes")
            devices = owner.devices()["devices"]
            connection = {"endpoint": running.record["endpoint"], "session": running.record["session"],
                          "generation": 0}
            number = self.index + 1
            directory = self.public / f"episode_{number:02d}"
            directory.mkdir()
            robot = yaml.safe_load((Path(running.record["directory"]) / "server/robot/workspace.yaml").read_text())
            # The task instruction owns clock and budget policy, not catalog defaults.
            robot["safety"] = {"source": "user", "notes":
                               "Follow instruction.md for task-specific limits."}
            export_documentation(robot, devices, directory, connection)
            export_device_resources(Path(running.record["directory"]) / "server/robot",
                                    devices, directory)
            if "instruction_template" in spec:
                instruction = resolve_instruction(spec, owner.request("environment.describe"))
                write_json(directory / "instruction.json", instruction)
                write_json(Path(running.record["directory"]) / "evidence/instruction.json", instruction)
            write_json(self.public / "current.json", {
                "episode": number, "episodes": len(self.config["episodes"]),
                "directory": directory.name, "max_steps": spec["max_steps"],
            })
            self.initializations.append(initialization)
            self.index = number
        except BaseException:
            running.close()
            self.running = None
            raise

    def finish(self, number):
        if type(number) is not int or not 1 <= number <= len(self.config["episodes"]):
            raise ValueError("Invalid episode number")
        if number <= len(self.records):
            return self.records[number - 1]
        if number != self.index or self.running is None:
            raise ValueError("Episode is not active")
        if self.config.get("provider") == "rosbridge":
            from .ros_runtime import finish

            return finish(self, number)
        if self.config.get("provider") == "robobridge":
            from .bridge_runtime import finish

            return finish(self, number)
        running = self.running
        evidence = Path(running.record["directory"]) / "evidence"
        report = {"episode": number, "seed": self.config["episodes"][number - 1]["seed"],
                  "session": running.record["session"], "valid": False}
        try:
            client = Client(running.record["socket"], session=running.record["session"], generation=0)
            client.request("simulation.stop")
            terminal = read_json(evidence / "terminal.json")
            if self.initializations[number - 1] is not None:
                report["initialization"] = self.initializations[number - 1]
            report.update(terminal=terminal, valid=True)
        except (OSError, ValueError, RuntimeError) as exc:
            report["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            running.close()
            self.running = None
        target = self.private / f"episode_{number:02d}"
        target.mkdir()
        # Both directories are in the owner volume; avoid copying large recordings.
        evidence.rename(target / "evidence")
        write_json(target / "result.json", report)
        self.records.append(report)
        write_json(self.private / "episodes.json", self.records)
        return report

    def close(self):
        if self.running is not None:
            self.running.close()
            self.running = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--root", type=Path, default=Path("/run/rlebench"))
    args = parser.parse_args()
    coordinator = Coordinator(read_json(args.config), args.root)

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(1200)
            try:
                raw = self.rfile.readline(4097)
                if len(raw) > 4096:
                    raise ValueError("Oversized owner command")
                request = json.loads(raw)
                if set(request) != {"op", "episode"}:
                    raise ValueError("Invalid owner command")
                if request["op"] == "finish":
                    value = coordinator.finish(request["episode"])
                elif request["op"] == "advance" and request["episode"] == coordinator.index:
                    coordinator.start_next()
                    value = {"episode": coordinator.index}
                else:
                    raise ValueError("Unknown owner command")
                result = {"ok": True, "result": value}
            except Exception as exc:
                result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            self.wfile.write(json.dumps(result).encode() + b"\n")

    coordinator.start_next()
    socket_path = coordinator.private / "control.sock"
    with socketserver.UnixStreamServer(str(socket_path), Handler) as server:
        os.chmod(socket_path, 0o600)
        for signum in (signal.SIGTERM, signal.SIGINT):
            signal.signal(signum, lambda *_: threading.Thread(target=server.shutdown).start())
        try:
            server.serve_forever()
        finally:
            coordinator.close()


if __name__ == "__main__":
    main()
