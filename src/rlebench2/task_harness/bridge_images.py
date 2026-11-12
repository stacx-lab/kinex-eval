"""Self-contained RoboBridge images from pinned sources and explicit asset depots."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from rlebench2.io import digest, write_json
from rlebench2.prepare import command
from rlebench2.vendor import ROBOBRIDGE_INPUTS, copy_inputs

from .images import prepare_task_image  # noqa: F401

SIMULATOR_INPUTS = ('src/rlebench2/task_harness/bridge_images.py',
                    'src/rlebench2/task_harness/templates/bridge')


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
    from robobridge.sources import selected

    directory, project = Path(directory), Path(project)
    context = directory / 'context'
    context.mkdir(parents=True)
    copy_inputs(project, context / 'robobridge', ROBOBRIDGE_INPUTS)
    shutil.copy2(uv, context / 'uv')
    shutil.copy2(Path(__file__).parent / 'templates/bridge/install.py', context / 'install.py')
    recipe = json.loads((project / 'runtime/environments.json').read_text())[backend]
    asset_project = Path(asset_project or project)
    options = []
    copies = []
    assets = []
    asset_paths = []
    for i, relative in enumerate(recipe['asset_paths']):
        path = (asset_project / recipe['source'] / relative).resolve()
        if not path.is_dir():
            raise ValueError(f'Prepare RoboBridge assets before building the image: {path}')
        asset_paths.append(path)
        options += ['--build-context', f'assets{i}={path}']
        copies.append(f'COPY --from=assets{i} / /opt/robobridge/{recipe["source"]}/{relative}/')
        assets.append({'path': relative, 'source': str(path)})
    require_build_space(asset_paths)
    base = {'libero': 'ubuntu:24.04', 'robotwin': 'nvidia/cuda:12.6.3-devel-ubuntu24.04',
            'robodojo': 'nvidia/cuda:12.8.1-devel-ubuntu24.04'}[backend]
    dockerfile = f'''# syntax=docker/dockerfile:1
FROM {base}
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv build-essential ca-certificates git ffmpeg libgl1 libegl1 libglib2.0-0 libsm6 libxext6 libxrender1 libgomp1 libvulkan1 libx11-6 libxi6 libxrandr2 libxcursor1 libxinerama1 libasound2t64 libnss3 libdbus-1-3 libxt6t64 libglu1-mesa && rm -rf /var/lib/apt/lists/*
COPY uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_LINK_MODE=copy PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 OMNI_KIT_ACCEPT_EULA=YES TORCH_CUDA_ARCH_LIST="8.0;8.6;8.9;9.0" MAX_JOBS=4
COPY robobridge/ /opt/robobridge/
RUN uv venv --python /usr/bin/python3 /opt/bootstrap && uv pip install --python /opt/bootstrap/bin/python /opt/robobridge
COPY install.py /opt/install.py
RUN /opt/bootstrap/bin/python /opt/install.py {backend} sources
{chr(10).join(copies)}
WORKDIR /opt/robobridge
RUN /opt/bootstrap/bin/python /opt/install.py {backend} && uv cache clean
RUN mkdir -p /usr/share/glvnd/egl_vendor.d /usr/share/vulkan/icd.d
COPY 10_nvidia.json /usr/share/glvnd/egl_vendor.d/10_nvidia.json
COPY nvidia_icd.json /usr/share/vulkan/icd.d/nvidia_icd.json
ENV ROBOBRIDGE_ROOT=/opt/robobridge NVIDIA_DRIVER_CAPABILITIES=all MUJOCO_GL=egl VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json PATH=/opt/sim-env/bin:$PATH
'''
    (context / 'Dockerfile').write_text(dockerfile)
    resources = Path(__file__).parent / 'templates/simulator'
    for name in ('10_nvidia.json', 'nvidia_icd.json'):
        shutil.copy2(resources / name, context / name)
    for key, value in (labels or {}).items():
        options += ['--label', f'{key}={value}']
    image_file = directory / 'image.id'
    command(['docker', 'build', '--progress=plain', '--iidfile', image_file, '--tag', tag, *options, context])
    image = image_file.read_text().strip()
    container = subprocess.check_output(['docker', 'create', image, 'true'], text=True).strip()
    export = directory / 'export'
    export.mkdir()
    try:
        command(['docker', 'cp', f'{container}:/opt/rlebench-export/.', export])
    finally:
        command(['docker', 'rm', container])
    deployment = directory / 'deployment.json'
    write_json(deployment, {
        'schema': 'robobridge/deployment/1', 'provider': 'robobridge', 'backend': backend,
        'image': image, 'legacy_tree_required': False, 'mounts': [], 'interpreter_mode': 'image',
        'environment': {'OMNI_KIT_ACCEPT_EULA': 'YES'} if backend == 'robodojo' else {},
        'runtime_options': {'shm_size': '8gb'}, 'assets': assets,
        'source_identities': {'sources': selected(project, [backend]),
                              'dependency_lock_sha256': digest(project / recipe['lock'])},
        'upstream_lock_sha256': digest(project / 'upstreams.lock.json'),
        'dependency_lock_sha256': digest(project / recipe['lock']),
    })
    return {'deployment': str(deployment), 'source': str(export / 'source/tasks'),
            'catalog': str(export / 'catalog')}
