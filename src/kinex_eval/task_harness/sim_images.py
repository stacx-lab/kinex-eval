"""Build Kinex-Sim runtimes and link a read-only external asset store."""

import os
import shutil
import subprocess
from pathlib import Path

from kinex_eval.io import command, write_json
from kinex_eval.vendor import KINEX_SIM_INPUTS, copy_inputs

from .backends import BACKENDS

ASSET_ROOT = "/opt/kinex-assets"


def asset_mount(assets, backend):
    """Use exactly the same path for preparation and execution (the links are absolute). A simulator variant such
    as robotwin-plus mounts the asset store it shares."""
    return {"type": "bind", "source": str(assets), "target": f"{ASSET_ROOT}/{BACKENDS[backend].assets or backend}",
            "read_only": True, "bind": {"create_host_path": False}}


def link_assets(runtime, backend, assets, tag):
    """A local bind never enters the BuildKit context. Only links and readiness records persist."""
    mount = asset_mount(assets, backend)
    container = subprocess.check_output([
        "docker", "create", "--network", "none", "--mount",
        f"type=bind,src={mount['source']},dst={mount['target']},readonly",
        # The offline import check has no GPU. Allow Mesa here, retaining NVIDIA EGL for the run.
        runtime, "env", "-u", "__EGL_VENDOR_LIBRARY_FILENAMES",
        "/opt/bootstrap/bin/python", "-m", "kinex_sim", "prepare", backend, "--assets-only", "--json",
    ], text=True).strip()
    try:
        command(["docker", "start", "--attach", container])
        # A commit excludes mounted files. Restore a neutral command, never repeat preparation on boot.
        return subprocess.check_output(["docker", "commit", "--change", 'CMD ["/bin/bash"]', container, tag],
                                       text=True).strip()
    finally:
        command(["docker", "rm", "--force", container])


def require_build_space(required):
    """Reserve space for the runtime without scanning the external store."""
    if not os.environ.get("DOCKER_HOST", "unix://").startswith("unix://"):
        return  # A remote daemon's storage cannot be measured from this host.
    docker_root = subprocess.check_output(
        ["docker", "info", "--format", "{{.DockerRootDir}}"], text=True).strip()
    try:
        free = shutil.disk_usage(docker_root).free
    except OSError:
        return
    if free < required:
        raise ValueError(f"Insufficient Docker storage: {free / 1024**3:.1f} GiB free; "
                         f"allow {required / 1024**3:.1f} GiB for runtime layers and dependencies. "
                         "Use a Docker daemon with more free storage; existing images were preserved.")


def prepare_simulator(directory, *, backend, project, uv, tag, labels=None):
    from kinex_sim.assets import asset_root
    from kinex_sim.catalog import instances, simulator, tasks

    directory, project = Path(directory), Path(project)
    pixi = shutil.which("pixi")
    if not pixi:
        raise ValueError("Install Pixi before preparing kinex-sim images")
    licenses = BACKENDS[backend].licenses
    if any(os.environ.get(key, "").upper() != "YES" for key in licenses):
        raise ValueError("Simulator preparation requires explicit existing license acceptance: "
                         + ", ".join(licenses))
    # A simulator variant such as robotwin-plus shares another simulator's asset store.
    assets = (asset_root(project) / (BACKENDS[backend].assets or backend)).resolve()
    bundled = backend == "handson"
    if not bundled and not assets.is_dir():
        raise ValueError(f"Prepare kinex-sim {backend} assets first; missing {assets}")
    isaac_sim = BACKENDS[backend].isaac_sim
    require_build_space((40 if isaac_sim else 8) * 1024**3)
    context = directory / "context"
    context.mkdir(parents=True)
    snapshot = context / "kinex-sim"
    copy_inputs(project, snapshot, KINEX_SIM_INPUTS, dereference=True)
    inventory = [{key: task[key] for key in ("id", "native_task", "max_steps") if key in task}
                 for task in tasks(snapshot, backend).values()]
    identities = {}
    if backend in {"robodojo", "handson"}:
        identities["manifest"] = {"source_revision": simulator(backend, project)[2]["source_revision"]}
    if backend == "robodojo":
        layouts = instances(backend, project)
        for task in inventory:
            task["saved_layouts"] = layouts[task["id"]]
    shutil.copy2(uv, context / "uv")
    shutil.copy2(pixi, context / "pixi")
    base = "nvidia/cuda:12.8.1-devel-ubuntu24.04" if isaac_sim else "ubuntu:24.04"
    accepted = "".join(f" {key}=YES" for key in licenses)
    stage = "" if bundled else "--runtime-only"
    recipe = f'''# syntax=docker/dockerfile:1
FROM {base}
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv build-essential ca-certificates git openssl ffmpeg libgl1 libegl1 libglib2.0-0 libsm6 libxext6 libxrender1 libgomp1 libvulkan1 libx11-6 libxi6 libxrandr2 libxcursor1 libxinerama1 libasound2t64 libnss3 libdbus-1-3 libxt6t64 libglu1-mesa && rm -rf /var/lib/apt/lists/*
COPY uv pixi /usr/local/bin/
COPY kinex-sim/ /opt/kinex-sim/
ENV KINEX_SIM_ASSET_ROOT={ASSET_ROOT}
ENV UV_LINK_MODE=copy PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 OMNI_KIT_ACCEPT_EULA=YES KINEX_SIM_PROJECT=/opt/kinex-sim NVIDIA_DRIVER_CAPABILITIES=all MUJOCO_GL=egl{accepted}
WORKDIR /opt/kinex-sim
RUN uv venv --python /usr/bin/python3 /opt/bootstrap && uv pip install --python /opt/bootstrap/bin/python '/opt/kinex-sim[cli]'
RUN /opt/bootstrap/bin/python -m kinex_sim prepare {backend} --project /opt/kinex-sim {stage} --json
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
    if bundled:
        options += ["--tag", tag]
    command(["docker", "build", "--progress=plain", "--iidfile", image_file, *options, context])
    image = image_file.read_text().strip()
    if not bundled:
        image = link_assets(image, backend, assets, tag)
    image_file.write_text(image + "\n")
    source = directory / "source"
    source.mkdir()
    write_json(source / "tasks.json", inventory)
    deployment = directory / "deployment.json"
    write_json(deployment, {
        "schema": "kinex-sim/deployment/1", "provider": "kinex-sim", "backend": backend,
        "image": image, "runtime_options": {"shm_size": "8gb"},
        **({} if bundled else {"asset_directory": str(assets)}),
        "source_identities": identities,
    })
    return {"deployment": str(deployment), "source": str(source)}
