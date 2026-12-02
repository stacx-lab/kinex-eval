"""Self-contained kinex-sim simulator images using its locked Pixi preparation."""

import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

from kinex_eval.io import command, digest, write_json
from kinex_eval.vendor import KINEX_SIM_INPUTS, copy_inputs

from .backends import BACKENDS

SIMULATOR_INPUTS = ("src/kinex_eval/task_harness/ros_images.py",
                    "src/kinex_eval/task_harness/backends.py",
                    "src/kinex_eval/task_harness/templates/simulator/10_nvidia.json",
                    "src/kinex_eval/task_harness/templates/simulator/nvidia_icd.json")


def freeze_robodojo_layouts(inventory, directory):
    """Export the native numeric file order and bytes for offline scene sampling."""
    for entry in inventory:
        native = entry["native_task"]
        pattern = re.compile(rf"{re.escape(native)}_\d+\.json")
        files = sorted((p for p in Path(directory).iterdir() if pattern.fullmatch(p.name)),
                       key=lambda p: int(p.stem.rsplit("_", 1)[-1]))
        if not files:
            raise ValueError(f"Missing native saved layouts: {native}")
        entry["saved_layouts"] = [{"layout_id": index, "layout_file": path.name,
                                   "layout_sha256": digest(path)} for index, path in enumerate(files)]


def require_build_space(asset_paths, *, overhead_bytes=8 * 1024**3):
    """Fail before filling a local Docker filesystem with duplicate asset layers."""
    if not os.environ.get("DOCKER_HOST", "unix://").startswith("unix://"):
        return  # A remote daemon's storage cannot be measured from this host.
    docker_root = subprocess.check_output(
        ["docker", "info", "--format", "{{.DockerRootDir}}"], text=True).strip()
    try:
        free = shutil.disk_usage(docker_root).free
    except OSError:
        return
    asset_bytes = sum(path.stat().st_size for root in asset_paths
                      for path in root.rglob("*") if path.is_file())
    required = 2 * asset_bytes + overhead_bytes
    if free < required:
        raise ValueError(f"Insufficient Docker storage: {free / 1024**3:.1f} GiB free; "
                         f"allow {required / 1024**3:.1f} GiB for assets, layers and dependencies. "
                         "Use a Docker daemon with more free storage; existing images were preserved.")


def prepare_simulator(directory, *, backend, project, uv, tag, labels=None, asset_project=None):
    directory, project = Path(directory), Path(project)
    pixi = shutil.which("pixi")
    if not pixi:
        raise ValueError("Install Pixi before preparing kinex-sim images")
    licenses = BACKENDS[backend].licenses
    if any(os.environ.get(key, "").upper() != "YES" for key in licenses):
        raise ValueError("Simulator preparation requires explicit existing license acceptance: "
                         + ", ".join(licenses))
    # Assets stay with the operator's kinex-sim checkout, not the staged source snapshot; a simulator variant such
    # as robotwin-plus shares another simulator's store.
    namespace = BACKENDS[backend].assets or backend
    assets = Path(os.environ.get("KINEX_SIM_ASSET_ROOT",
                                Path(asset_project or project) / ".runtime/assets")) / namespace
    if not assets.is_dir():
        raise ValueError(f"Prepare kinex-sim {backend} assets first; missing {assets}")
    # Isaac Sim, CUDA and Pixi need space beyond both copies of the asset context.
    isaac_sim = BACKENDS[backend].isaac_sim
    require_build_space([assets], overhead_bytes=(40 if isaac_sim else 8) * 1024**3)
    context = directory / "context"
    context.mkdir(parents=True)
    copy_inputs(project, context / "kinex-sim", KINEX_SIM_INPUTS, dereference=True)
    shutil.copy2(uv, context / "uv")
    shutil.copy2(pixi, context / "pixi")
    manifest = tomllib.loads((project / f"simulators/{backend}/simulator.toml").read_text())
    base = "nvidia/cuda:12.8.1-devel-ubuntu24.04" if isaac_sim else "ubuntu:24.04"
    accepted = "".join(f" {key}=YES" for key in licenses)
    recipe = f'''# syntax=docker/dockerfile:1
FROM {base}
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv build-essential ca-certificates git openssl ffmpeg libgl1 libegl1 libglib2.0-0 libsm6 libxext6 libxrender1 libgomp1 libvulkan1 libx11-6 libxi6 libxrandr2 libxcursor1 libxinerama1 libasound2t64 libnss3 libdbus-1-3 libxt6t64 libglu1-mesa && rm -rf /var/lib/apt/lists/*
COPY uv pixi /usr/local/bin/
COPY kinex-sim/ /opt/kinex-sim/
COPY --from=assets / /opt/kinex-sim/.runtime/assets/{namespace}/
ENV UV_LINK_MODE=copy PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 OMNI_KIT_ACCEPT_EULA=YES KINEX_SIM_PROJECT=/opt/kinex-sim NVIDIA_DRIVER_CAPABILITIES=all MUJOCO_GL=egl{accepted}
WORKDIR /opt/kinex-sim
RUN uv venv --python /usr/bin/python3 /opt/bootstrap && uv pip install --python /opt/bootstrap/bin/python '/opt/kinex-sim[cli]'
RUN /opt/bootstrap/bin/python -m kinex_sim prepare {backend} --project /opt/kinex-sim --json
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
    if backend == "robodojo":
        from kinex_eval.io import read_json

        asset_revision = read_json(assets / "source.json")["sha"]
        layouts = assets / "assets" / asset_revision / "data/Assets/Eval_Layout/RoboDojo/arx_x5/0"
        freeze_robodojo_layouts(inventory, layouts)
    write_json(source / "tasks.json", inventory)
    catalog = directory / "catalog"
    shutil.copytree(project / "catalog/robots", catalog)
    deployment = directory / "deployment.json"
    write_json(deployment, {
        "schema": "kinex-sim/deployment/1", "provider": "kinex-sim", "backend": backend,
        "image": image_file.read_text().strip(), "legacy_tree_required": False,
        "mounts": [], "interpreter_mode": "image", "runtime_options": {"shm_size": "8gb"},
        "source_identities": {"manifest": manifest, "pixi_lock_sha256": digest(project / "pixi.lock")},
    })
    return {"deployment": str(deployment), "source": str(source), "catalog": str(catalog)}
