"""Build RoboCasa inside its final image, then export evaluation metadata."""

import shutil
import subprocess
from pathlib import Path

from rlebench2.io import digest, read_json, write_json
from rlebench2.prepare import command
from rlebench2.vendor import ROBOENV_INPUTS, copy_inputs

from .assets import prepare as prepare_assets


def prepare_simulator(directory, *, project, uv, tag, labels=None):
    assets, receipts = prepare_assets(project)
    directory = Path(directory)
    context = directory / "context"
    resources = Path(__file__).parent / "_template/simulator"
    shutil.copytree(resources, context)
    # Deliberately exclude .gitmodules: this snapshot has no Git index. RoboEnv
    # registers the sources from upstreams.lock.json in a fresh image-local repo.
    copy_inputs(project, context / "RoboEnv", ROBOENV_INPUTS)
    shutil.copy2(uv, context / "uv")
    # Only public checksum receipts belong in the image, not private download logs.
    receipt_context = context / "asset-receipts"
    receipt_context.mkdir()
    for receipt in receipts.glob("*.json"):
        shutil.copy2(receipt, receipt_context / receipt.name)
    image_file = directory / "image.id"
    options = [item for key, value in (labels or {}).items() for item in ("--label", f"{key}={value}")]
    command(["docker", "build", "--progress=plain", "--iidfile", image_file,
             "--tag", tag, "--build-context", f"robocasa-assets={assets}", *options, context])
    image = image_file.read_text().strip()
    container = subprocess.check_output(["docker", "create", image], text=True).strip()
    export = directory / "export"
    export.mkdir()
    try:
        command(["docker", "cp", f"{container}:/opt/rlebench-export/.", export])
    finally:
        command(["docker", "rm", container])
    inventory = read_json(export / "source/inventory.json")
    preparation = read_json(export / "preparation.json")
    if preparation.get("downloaded_assets_verified") is not True:
        raise ValueError("Simulator image did not verify its RoboCasa assets")
    deployment = directory / "deployment.json"
    write_json(deployment, {
        "schema": "roboenv/deployment/1", "backend": "robocasa", "image": image,
        "legacy_tree_required": False, "interpreter_mode": "image", "mounts": [],
        "environment": {}, "source_revisions": inventory["source_revisions"],
        "upstream_lock_sha256": digest(project / "upstreams.lock.json"),
    })
    return {"deployment": str(deployment), "source": str(export / "source/tasks"),
            "catalog": str(export / "catalog")}
