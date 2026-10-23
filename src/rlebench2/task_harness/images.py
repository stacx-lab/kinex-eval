"""Build native images using RoboEnv's selected source and asset owners."""

import os
import shutil
import subprocess
from pathlib import Path

from rlebench2.io import command, digest, read_json, write_json
from rlebench2.vendor import ROBOENV_INPUTS, copy_inputs

from . import RUNTIME_SCHEMA

SIMULATOR_INPUTS = (
    "src/rlebench2/task_harness/images.py",
    "src/rlebench2/task_harness/robocasa_assets.py",
    "src/rlebench2/task_harness/templates/simulator",
    "src/rlebench2/task_harness/templates/robocasa",
)


def prepare_assets(project):
    from .robocasa_assets import prepare

    return prepare(project)


def prepare_simulator(directory, *, backend, project, uv, tag, labels=None, asset_family=None):
    required = {"robocasa": (), "libero": (), "robotwin": (), "robodojo": ("OMNI_KIT_ACCEPT_EULA",),
                "simple": ("OMNI_KIT_ACCEPT_EULA",),
                "isaaclab": ("OMNI_KIT_ACCEPT_EULA",),
                "behavior": ("OMNI_KIT_ACCEPT_EULA", "ROBOENV_BEHAVIOR_ACCEPT_LICENSE")}[backend]
    if any(os.environ.get(key, "").upper() != "YES" for key in required):
        raise ValueError("Simulator preparation requires explicit existing license acceptance: "
                         + ", ".join(required))
    directory = Path(directory)
    context = directory / "context"
    shutil.copytree(Path(__file__).parent / "templates/simulator", context)
    copy_inputs(project, context / "RoboEnv", ROBOENV_INPUTS)
    shutil.copy2(uv, context / "uv")
    isaac = backend in {"robodojo", "behavior", "simple", "isaaclab"}
    base = "nvidia/cuda:12.8.1-devel-ubuntu24.04" if isaac else "ubuntu:24.04"
    options = [item for key, value in (labels or {}).items() for item in ("--label", f"{key}={value}")]
    if asset_family is not None:
        if (backend, asset_family) != ("isaaclab", "chemlab"):
            raise ValueError("Unsupported native asset family")
        from roboenv.provisioning.chemlab_assets import REVISION, asset_root, prepare

        assets = asset_root()
        prepare(assets)
        # Retain the complete Git/LFS depot so the provider verifies the same
        # released resources inside the image and again at native startup.
        dockerfile = context / "Dockerfile"
        dockerfile.write_text(dockerfile.read_text().replace(
            "COPY install.py", f"COPY --from=chemlab-assets / /opt/roboenv/assets/chemlab/{REVISION}/\n"
            "COPY install.py"))
        options += ["--build-context", f"chemlab-assets={assets}", "--build-arg", f"ASSET_FAMILY={asset_family}"]
    if backend == "robocasa":
        assets, receipts = prepare_assets(project)
        shutil.copy2(Path(__file__).parent / "templates/robocasa/Dockerfile", context / "Dockerfile")
        receipt_context = context / "asset-receipts"
        receipt_context.mkdir()
        for receipt in receipts.glob("*.json"):
            shutil.copy2(receipt, receipt_context / receipt.name)
        options += ["--build-context", f"robocasa-assets={assets}"]
    for key in required:
        options += ["--build-arg", f"{key}=YES"]
    image_file = directory / "image.id"
    command(["docker", "build", "--progress=plain", "--iidfile", image_file, "--tag", tag,
             "--build-arg", f"SIM_BASE={base}", "--build-arg", f"BACKEND={backend}", *options, context])
    image = image_file.read_text().strip()
    container = subprocess.check_output(["docker", "create", image], text=True).strip()
    export = directory / "export"
    export.mkdir()
    try:
        command(["docker", "cp", f"{container}:/opt/rlebench-export/.", export])
    finally:
        command(["docker", "rm", container])
    preparation = read_json(export / "preparation.json")
    verification = {"robocasa": "downloaded_assets_verified", "libero": "environment_assets_verified"}.get(
        backend, "selected_assets_verified")
    if preparation.get(verification) is not True:
        raise ValueError("Selected native assets were not verified inside the image")
    inventory = read_json(export / "source/inventory.json")
    deployment = directory / "deployment.json"
    write_json(deployment, {
        "schema": "roboenv/deployment/1", "backend": backend, "image": image,
        "legacy_tree_required": False, "interpreter_mode": "image", "mounts": [],
        "environment": {key: "YES" for key in required},
        "runtime_options": {"shm_size": "8gb" if isaac else "4gb"},
        "source_revisions": inventory["source_revisions"],
        "upstream_lock_sha256": digest(project / "upstreams.lock.json"),
        **({"asset_directory": f"/opt/roboenv/assets/chemlab/{REVISION}"}
           if asset_family == "chemlab" else {}),
    })
    return {"deployment": str(deployment), "source": str(export / "source/tasks"),
            "catalog": str(export / "catalog")}


def prepare_task_image(directory, *, deployment, sdk_wheel, bench_wheel, runtime_wheel=None,
                       tag=None, labels=None):
    base = read_json(deployment)
    import json
    tags = json.loads(subprocess.check_output(
        ["docker", "image", "inspect", base["image"], "--format", "{{json .RepoTags}}"], text=True))
    if not tags:
        raise ValueError("Simulator base needs a local image tag; rerun prepare-sim")
    directory = Path(directory)
    wheels = directory / "wheels"
    wheels.mkdir(parents=True)
    for wheel in (sdk_wheel, bench_wheel, runtime_wheel):
        if wheel is not None:
            shutil.copy2(wheel, wheels / Path(wheel).name)
    template = "bridge-task-owner.Dockerfile" if base.get("schema") == "robobridge/deployment/1" else "task-owner.Dockerfile"
    shutil.copy2(Path(__file__).parent / "templates" / template, directory / "Dockerfile")
    options = [item for key, value in (labels or {}).items() for item in ("--label", f"{key}={value}")]
    if tag:
        options += ["--tag", tag]
    image_file = directory / "image.id"
    command(["docker", "build", "--iidfile", image_file, "--build-arg",
             f"SIM_IMAGE={sorted(tags)[0]}", *options, directory])
    result = directory / "deployment.json"
    write_json(result, {**base, "image": image_file.read_text().strip(),
                        "benchmark_runtime": RUNTIME_SCHEMA})
    return {"deployment": str(result)}
