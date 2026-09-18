"""Export native availability and public RoboCasa robot definitions for generation."""

import json
import shutil
from pathlib import Path

from roboenv.tasks.catalog import discover


def export_metadata(root, output, preparation_path):
    preparation = json.loads(preparation_path.read_text())
    if preparation.get("downloaded_assets_verified") is not True:
        raise RuntimeError("RoboCasa asset preparation did not complete")
    output.mkdir()
    discover(root, output / "source", backends=("robocasa",))
    shutil.copytree(root / "catalog/robots/robocasa", output / "catalog/robots/robocasa")
    shutil.copy2(preparation_path, output / "preparation.json")


if __name__ == "__main__":
    export_metadata(Path("/opt/roboenv/runtime"), Path("/opt/rlebench-export"),
                    Path("/opt/roboenv/preparation.json"))
