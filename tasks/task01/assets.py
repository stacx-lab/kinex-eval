"""Persist RoboEnv-managed kitchen assets outside disposable Docker build outputs."""

import sys
from pathlib import Path

from roboenv.provisioning.robocasa_assets import prepare_assets
from roboenv.provisioning.sources import sync

from rlebench2.io import read_json


def prepare(project):
    project = Path(project)
    # No simulator interpreter is installed on the host. RoboEnv owns acquisition,
    # pin checks, bundle verification and missing/corrupt asset repair.
    print("[prepare] Synchronizing persistent RoboCasa sources", file=sys.stderr, flush=True)
    if not sync(project, backends=("robocasa",))["ready"]:
        raise ValueError("RoboEnv sources do not match the pinned RoboCasa configuration")
    origin = project / ".rlebench-source.json"
    source = read_json(origin).get("source") if origin.is_file() else None
    prepare_assets(project, reuse_from=source,
                   progress=lambda message: print("[prepare] " + message, file=sys.stderr, flush=True))
    return (project / "third_party/robocasa/robocasa/models/assets",
            project / ".cache/roboenv/assets/robocasa")
