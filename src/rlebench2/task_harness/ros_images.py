"""Self-contained rosbridge simulator images using its locked Pixi preparation."""

import os
import shutil
import tomllib
from pathlib import Path

from rlebench2.io import command, digest, write_json
from rlebench2.vendor import ROSBRIDGE_INPUTS, copy_inputs

from .bridge_images import require_build_space


def prepare_simulator(directory, *, backend, project, uv, tag, labels=None, asset_project=None):
    directory, project = Path(directory), Path(project)
    pixi = shutil.which("pixi")
    if not pixi:
        raise ValueError("Install Pixi before preparing rosbridge images")
    manifest = tomllib.loads((project / f"simulators/{backend}/simulator.toml").read_text())
    asset_namespace = manifest.get("asset_namespace", backend)
    assets = Path(os.environ.get("ROSBRIDGE_ASSET_ROOT",
                                Path(asset_project or project) / ".runtime/assets")) / asset_namespace
    if not assets.is_dir():
        raise ValueError(f"Prepare rosbridge {backend} assets first; missing {assets}")
    # Isaac Sim, CUDA and Pixi need space beyond both copies of the asset context.
    require_build_space([assets], overhead_bytes=(40 if backend == "robodojo" else 8) * 1024**3)
    context = directory / "context"
    context.mkdir(parents=True)
    copy_inputs(project, context / "rosbridge", ROSBRIDGE_INPUTS, dereference=True)
    shutil.copy2(uv, context / "uv")
    shutil.copy2(pixi, context / "pixi")
    base = "nvidia/cuda:12.8.1-devel-ubuntu24.04" if backend == "robodojo" else "ubuntu:24.04"
    recipe = f'''# syntax=docker/dockerfile:1
FROM {base}
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv build-essential ca-certificates git openssl ffmpeg libgl1 libegl1 libglib2.0-0 libsm6 libxext6 libxrender1 libgomp1 libvulkan1 libx11-6 libxi6 libxrandr2 libxcursor1 libxinerama1 libasound2t64 libnss3 libdbus-1-3 libxt6t64 libglu1-mesa && rm -rf /var/lib/apt/lists/*
COPY uv pixi /usr/local/bin/
COPY rosbridge/ /opt/rosbridge/
COPY --from=assets / /opt/rosbridge/.runtime/assets/{asset_namespace}/
ENV UV_LINK_MODE=copy PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 OMNI_KIT_ACCEPT_EULA=YES ROSBRIDGE_PROJECT=/opt/rosbridge NVIDIA_DRIVER_CAPABILITIES=all MUJOCO_GL=egl
WORKDIR /opt/rosbridge
RUN uv venv --python /usr/bin/python3 /opt/bootstrap && uv pip install --python /opt/bootstrap/bin/python /opt/rosbridge
RUN /opt/bootstrap/bin/python -m rosbridge prepare {backend} --project /opt/rosbridge --json
RUN mkdir -p /usr/share/glvnd/egl_vendor.d /usr/share/vulkan/icd.d
COPY 10_nvidia.json /usr/share/glvnd/egl_vendor.d/10_nvidia.json
COPY nvidia_icd.json /usr/share/vulkan/icd.d/nvidia_icd.json
ENV VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/10_nvidia.json
'''
    (context / "Dockerfile").write_text(recipe)
    for name in ("10_nvidia.json", "nvidia_icd.json"):
        shutil.copy2(Path(__file__).parent / "templates/simulator" / name, context / name)
    image_file = directory / "image.id"
    options = [item for key, value in (labels or {}).items() for item in ("--label", f"{key}={value}")]
    command(["docker", "build", "--progress=plain", "--iidfile", image_file, "--tag", tag,
             "--build-context", f"assets={assets.resolve()}", *options, context])
    source = directory / "source"
    source.mkdir()
    inventory = tomllib.loads((project / f"simulators/{backend}/tasks.toml").read_text())["tasks"]
    write_json(source / "tasks.json", inventory)
    catalog = directory / "catalog"
    shutil.copytree(project / "catalog/robots", catalog)
    deployment = directory / "deployment.json"
    write_json(deployment, {
        "schema": "rosbridge/deployment/1", "provider": "rosbridge", "backend": backend,
        "image": image_file.read_text().strip(), "legacy_tree_required": False,
        "mounts": [], "interpreter_mode": "image", "runtime_options": {"shm_size": "8gb"},
        "source_identities": {"manifest": manifest, "pixi_lock_sha256": digest(project / "pixi.lock")},
    })
    return {"deployment": str(deployment), "source": str(source), "catalog": str(catalog)}
