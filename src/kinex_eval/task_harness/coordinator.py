"""Owner-side episode lifecycle. Never accepts task parameters from an agent."""

import argparse
import json
import os
import signal
import socketserver
import threading
from pathlib import Path

from kinex_eval.io import read_json

from . import handson, sim_options
from .sim_runtime import finish, start


class Coordinator:
    def __init__(self, config, root, *, options=None):
        self.config = config
        self.options = options or {}
        self.root = Path(root)
        self.private = self.root / "private"
        self.public = self.root / "public"
        self.private.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.private.chmod(0o700)
        self.public.mkdir(parents=True, exist_ok=True)
        self.index = 0
        self.running = None
        self.records = []
        self.descriptions = []

    def start_next(self):
        if self.index == len(self.config["episodes"]):
            return
        if self.running is not None:
            raise RuntimeError("Previous environment is still owned")
        start(self)

    def finish(self, number):
        if type(number) is not int or not 1 <= number <= len(self.config["episodes"]):
            raise ValueError("Invalid episode number")
        if number <= len(self.records):
            return self.records[number - 1]
        if number != self.index or self.running is None:
            raise ValueError("Episode is not active")
        return finish(self, number)

    def close(self):
        if self.running is not None:
            self.running.close()
            self.running = None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--root", type=Path, default=Path("/run/kinex-eval"))
    args = parser.parse_args()
    config = read_json(args.config)
    options = sim_options.load()
    if config["episodes"][0].get("evaluation", {}).get("protocol") == handson.PROTOCOL:
        handson.validate_overrides(options)
        handson.select_candidate(config)
    if options:
        from kinex_sim.catalog import simulator

        if "seed" in options and len(config["episodes"]) != 1:
            raise ValueError("--sim-seed names one episode's seed; this protocol plans several in one container")
        backend = config["episodes"][0]["task"]["id"].split("/", 1)[0]
        scene = simulator(backend, config["runtime_root"])[2].get("scene_options", [])
        config["episodes"] = [sim_options.apply(spec, options, scene) for spec in config["episodes"]]
    coordinator = Coordinator(config, args.root, options=options)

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
