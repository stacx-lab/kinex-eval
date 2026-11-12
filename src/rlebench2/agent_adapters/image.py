"""Build the shared agent image with the selected Kinex installation."""

import re
import shutil
import subprocess
from pathlib import Path

from rlebench2.io import digest, identity, read_json, revision, write_json
from rlebench2.vendor import KINEX_INPUTS, KINEX_METADATA, copy_inputs


def node_version(source):
    version = (Path(source) / ".nvmrc").read_text().strip().removeprefix("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Kinex must pin an exact Node version in .nvmrc")
    return version


def stage_kinex(source, directory, *, uv):
    source, directory = Path(source), Path(directory)
    for name in KINEX_INPUTS:
        if name not in KINEX_METADATA and not (source / name).exists():
            raise ValueError(f"Missing Kinex source input: {name}")
    node_version(source)
    target = directory / "kinex"
    copy_inputs(source, target, KINEX_INPUTS)
    binaries = directory / "bin"
    binaries.mkdir()
    shutil.copy2(uv, binaries / "uv")
    files = {p.relative_to(directory).as_posix(): digest(p)
             for tree in (target, binaries) for p in sorted(tree.rglob("*")) if p.is_file()}
    provenance = source / ".rlebench-source.json"
    write_json(target / "installation.json", {"revision": revision(source), "identity": identity(files),
                                              "source": read_json(provenance) if provenance.is_file() else None,
                                              "version": read_json(source / "package.json").get("version")})


def prepare_agent(directory, *, sdk_wheel, bench_wheel, kinex, uv, tag=None, labels=None, ros=False):
    """Build the shared development image from the staged companion sources."""
    directory = Path(directory)
    (directory / "wheels").mkdir(parents=True)
    for wheel in (sdk_wheel, bench_wheel):
        shutil.copy2(wheel, directory / "wheels" / Path(wheel).name)
    stage_kinex(kinex, directory, uv=uv)
    resources = Path(__file__).with_name("Dockerfile")
    recipe = resources.read_text()
    if ros:
        pixi = shutil.which("pixi")
        if not pixi:
            raise ValueError("Install Pixi before building the Kinex ROS environment")
        shutil.copy2(pixi, directory / "bin/pixi")
        recipe += "\n" + resources.with_name("Dockerfile.ros").read_text()
    (directory / "Dockerfile").write_text(recipe)
    image_file = directory / "image.id"
    options = [item for key, value in (labels or {}).items() for item in ("--label", f"{key}={value}")]
    if tag:
        options += ["--tag", tag]
    subprocess.run(["docker", "build", "--build-arg", f"NODE_VERSION={node_version(kinex)}",
                    "--iidfile", str(image_file), *options, str(directory)], check=True)
    return {"agent_image": image_file.read_text().strip()}
