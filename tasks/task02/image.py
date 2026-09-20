"""Build the task owner layer over the independently prepared simulator base."""

import json
import shutil
import subprocess
from pathlib import Path

from rlebench2.io import read_json, write_json
from rlebench2.prepare import command


def prepare_task_image(directory, *, deployment, sdk_wheel, bench_wheel, runtime_wheel=None,
                       tag=None, labels=None):
    """Layer frequently changed benchmark code over the prepared simulator image."""
    base = read_json(deployment)
    # BuildKit needs a named FROM reference; a bare sha256 is parsed as a repository.
    tags = json.loads(subprocess.check_output(
        ["docker", "image", "inspect", base["image"], "--format", "{{json .RepoTags}}"], text=True))
    if not tags:
        raise ValueError("Simulator base needs a local image tag; rerun prepare-sim")
    directory = Path(directory)
    wheels = directory / "wheels"
    wheels.mkdir(parents=True)
    for wheel in (sdk_wheel, bench_wheel):
        shutil.copy2(wheel, wheels / Path(wheel).name)
    if runtime_wheel is not None:
        shutil.copy2(runtime_wheel, wheels / Path(runtime_wheel).name)
    harness = directory / "harness"
    harness.mkdir()
    for name in ("__init__.py", "coordinator.py"):
        shutil.copy2(Path(__file__).parent / "harness" / name, harness / name)
    shutil.copy2(Path(__file__).parent / "_template/task/Dockerfile", directory / "Dockerfile")
    image_file = directory / "image.id"
    options = [item for key, value in (labels or {}).items() for item in ("--label", f"{key}={value}")]
    if tag:
        options += ["--tag", tag]
    command(["docker", "build", "--iidfile", image_file,
             "--build-arg", f"SIM_IMAGE={sorted(tags)[0]}", *options, directory])
    result = directory / "deployment.json"
    write_json(result, {**base, "image": image_file.read_text().strip()})
    return {"deployment": str(result)}
