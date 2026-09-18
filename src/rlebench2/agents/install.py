"""Stage the local Kinex installation for the shared development image."""

import shutil
import subprocess
from pathlib import Path

from rlebench2.io import digest, identity, revision, write_json
from rlebench2.vendor import KINEX_INPUTS, copy_inputs


def stage_kinex(source, directory, *, bun, uv):
    source, directory = Path(source), Path(directory)
    for name in KINEX_INPUTS:
        if not (source / name).exists():
            raise ValueError(f"Missing Kinex source input: {name}")
    target = directory / "kinex"
    copy_inputs(source, target, KINEX_INPUTS)
    binaries = directory / "bin"
    binaries.mkdir()
    for name, executable in (("bun", bun), ("uv", uv)):
        shutil.copy2(executable, binaries / name)
    files = {p.relative_to(directory).as_posix(): digest(p)
             for tree in (target, binaries) for p in sorted(tree.rglob("*")) if p.is_file()}
    write_json(target / "installation.json", {"revision": revision(source), "identity": identity(files)})


def prepare_agent(directory, *, sdk_wheel, bench_wheel, kinex, bun, uv, tag=None, labels=None):
    """Build the shared development image from the staged companion sources."""
    directory = Path(directory)
    (directory / "wheels").mkdir(parents=True)
    for wheel in (sdk_wheel, bench_wheel):
        shutil.copy2(wheel, directory / "wheels" / Path(wheel).name)
    stage_kinex(kinex, directory, bun=bun, uv=uv)
    resources = Path(__file__).with_name("Dockerfile")
    (directory / "Dockerfile").write_text(resources.read_text())
    image_file = directory / "image.id"
    options = [item for key, value in (labels or {}).items() for item in ("--label", f"{key}={value}")]
    if tag:
        options += ["--tag", tag]
    subprocess.run(["docker", "build", "--iidfile", str(image_file), *options, str(directory)], check=True)
    return {"agent_image": image_file.read_text().strip()}
