"""Persist RoboEnv-managed RoboDojo assets outside disposable Docker build outputs."""

import sys
from pathlib import Path

from roboenv.provisioning.robodojo_assets import prepare_assets


def prepare(project):
    project = Path(project)
    # No simulator interpreter is installed on the host. RoboEnv owns acquisition, pin checks
    # and missing/corrupt file repair; a failed download resumes here instead of restarting
    # inside the image build. RoboEnv links third_party/RoboDojo/Assets to the depot.
    (project / "third_party/RoboDojo").mkdir(parents=True, exist_ok=True)
    report = prepare_assets(project,
                            progress=lambda message: print("[prepare] " + message,
                                                           file=sys.stderr, flush=True))
    # The depot holds the pinned inventory beside REVISION/Assets, as the image expects.
    return Path(report["asset_depot"]).parents[1]
