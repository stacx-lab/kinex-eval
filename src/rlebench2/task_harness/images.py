"""Build the benchmark task-owner image on a prepared rosbridge simulator base."""

import json
import shutil
import subprocess
from pathlib import Path

from rlebench2.io import command, read_json, write_json

from . import RUNTIME_SCHEMA


def prepare_task_image(directory, *, deployment, sdk_wheel, bench_wheel, tag=None, labels=None):
    base = read_json(deployment)
    tags = json.loads(subprocess.check_output(
        ["docker", "image", "inspect", base["image"], "--format", "{{json .RepoTags}}"], text=True))
    if not tags:
        raise ValueError("Simulator base needs a local image tag; rerun prepare-sim")
    directory = Path(directory)
    wheels = directory / "wheels"
    wheels.mkdir(parents=True)
    for wheel in (sdk_wheel, bench_wheel):
        shutil.copy2(wheel, wheels / Path(wheel).name)
    if base.get("schema") != "rosbridge/deployment/1":
        raise ValueError("Task images require a rosbridge simulator deployment")
    shutil.copy2(Path(__file__).parent / "templates/ros-task-owner.Dockerfile", directory / "Dockerfile")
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
