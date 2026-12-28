"""Build the shared agent image with the selected Kinex installation."""

import re
import shutil
import subprocess
from pathlib import Path

from kinex_eval.io import read_json, revision, write_json
from kinex_eval.vendor import (
    KINEX_METADATA,
    copy_inputs,
    kinex_inputs,
    kinex_version,
    python_kinex,
)


def node_version(source):
    if python_kinex(source):
        package = Path(source) / "src/kinex_cli/pi/package.json"
        engine = read_json(package).get("engines", {}).get("node", "")
        match = re.fullmatch(r">=(\d+\.\d+\.\d+)", engine)
        if not match:
            raise ValueError("Kinex Pi must declare its minimum Node version as >=X.Y.Z")
        return match[1]
    version = (Path(source) / ".nvmrc").read_text().strip().removeprefix("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Kinex must pin an exact Node version in .nvmrc")
    return version


def stage_kinex(source, directory, *, uv):
    source, directory = Path(source), Path(directory)
    inputs = kinex_inputs(source)
    for name in inputs:
        if name not in KINEX_METADATA and not (source / name).exists():
            raise ValueError(f"Missing Kinex source input: {name}")
    node_version(source)
    target = directory / "kinex"
    copy_inputs(source, target, inputs)
    binaries = directory / "bin"
    binaries.mkdir()
    shutil.copy2(uv, binaries / "uv")
    provenance = source / ".kinex-eval-source.json"
    write_json(target / "installation.json", {"revision": revision(source),
                                              "source": read_json(provenance) if provenance.is_file() else None,
                                              **({"runtime": "python"} if python_kinex(source) else {}),
                                              "version": kinex_version(source)})


def prepare_agent(directory, *, bench_wheel, kinex, uv, tag=None, labels=None):
    """Build the shared development image with Kinex and its ROS environment."""
    directory = Path(directory)
    (directory / "wheels").mkdir(parents=True)
    shutil.copy2(bench_wheel, directory / "wheels")
    stage_kinex(kinex, directory, uv=uv)
    pixi = shutil.which("pixi")
    if not pixi:
        raise ValueError("Install Pixi before building the Kinex ROS environment")
    shutil.copy2(pixi, directory / "bin/pixi")
    resources = Path(__file__).with_name("Dockerfile")
    suffix = "python" if python_kinex(kinex) else "node"
    if suffix == "python" and (agy := shutil.which("agy")):
        shutil.copy2(agy, directory / "bin/agy")
    recipe = resources.read_text() + "\n" + resources.with_name(f"Dockerfile.{suffix}").read_text()
    recipe += """
COPY wheels/ /opt/wheels/
RUN /opt/agent-python/bin/pip install --no-deps /opt/wheels/*.whl \
    && chmod -R go-rwx /opt/agent-python/lib/python*/site-packages/kinex_eval/task_harness \
    && rm -rf /opt/wheels
"""
    (directory / "Dockerfile").write_text(recipe)
    image_file = directory / "image.id"
    options = [item for key, value in (labels or {}).items() for item in ("--label", f"{key}={value}")]
    if tag:
        options += ["--tag", tag]
    subprocess.run(["docker", "build", "--build-arg", f"NODE_VERSION={node_version(kinex)}",
                    "--iidfile", str(image_file), *options, str(directory)], check=True)
    return {"agent_image": image_file.read_text().strip()}
