"""Image-local native installation and metadata export; never starts an episode."""

import json
import subprocess
import sys
from pathlib import Path

from export import export_metadata
from roboenv.provisioning.setup import install, prepare
from roboenv.provisioning.sources import sync


def prepare_selected(backend, root, prefix, asset_family=None):
    if (backend, asset_family) == ("isaaclab", "chemlab"):
        from roboenv.provisioning.chemlab_assets import verify_assets

        sync(root, [backend])
        report = install(backend, prefix, project=root)
        subprocess.run(["uv", "pip", "install", "--python", str(prefix / "bin/python"),
                        "-c", str(root / "runtime/locks/isaaclab-resolved.txt"),
                        "-r", str(root / "runtime/locks/chemlab.txt")], check=True)
        return {**report, "selected_assets_verified": True,
                "selected_asset_family": asset_family, "assets": verify_assets()}
    if backend == "robodojo":
        # task04 selects ARX X5. YAM conversion requires a native Isaac launch and
        # belongs to YAM preparation, not to this image build.
        from roboenv.provisioning.robodojo_assets import prepare_assets
        sync(root, [backend])
        report = install(backend, prefix, project=root)
        assets = prepare_assets(root)
        if assets.get("public_assets_verified") is not True:
            raise RuntimeError("RoboDojo ARX assets are not verified")
        return {**report, **assets, "selected_assets_verified": True,
                "selected_embodiment": "arx_x5"}
    report = prepare(backend, project=root, install_to=prefix)
    if backend == "libero":
        return report  # export_metadata checks the bundled native assets.
    if report.get("environment_assets_verified") is not True:
        raise RuntimeError("Native asset preparation is incomplete")
    return {**report, "selected_assets_verified": True}


def main(backend, asset_family=None):
    root = Path("/opt/roboenv/runtime")
    report = prepare_selected(backend, root, Path("/opt/sim-env"), asset_family)
    preparation = Path("/opt/roboenv/preparation.json")
    preparation.write_text(json.dumps(report, indent=2) + "\n")
    export_metadata(root, Path("/opt/rlebench-export"), preparation, backend=backend)


if __name__ == "__main__":
    main(*sys.argv[1:])
