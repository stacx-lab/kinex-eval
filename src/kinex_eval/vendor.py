"""Link the Kinex-Sim checkout and freeze Kinex sources without copying simulator assets or user state."""

import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from .io import revision, write_json

KINEX_SIM_INPUTS = (
    "pyproject.toml", "VERSION", "README.md", "pixi.toml", "pixi.lock", "src", "ros2",
    "simulators", "patches",
)

KINEX_METADATA = ("LICENSE", "THIRD_PARTY_NOTICES.txt")
KINEX_INPUTS = (
    "package.json", "package-lock.json", ".nvmrc", "tsconfig.json", "VERSION",
    "src", "packages/core", "packages/setup",
    "script", "assets", "bin", *KINEX_METADATA,
)


PYTHON_INPUTS = ("pyproject.toml", "uv.lock", "README.md", "VERSION", "src", *KINEX_METADATA)


def python_kinex(source):
    return (Path(source) / "src/kinex_cli").is_dir()


def kinex_inputs(source):
    if not python_kinex(source):
        return KINEX_INPUTS
    if (Path(source) / "src/kinex").is_dir():
        return PYTHON_INPUTS
    # Earlier Python snapshots shipped the program and calibration in two asset trees.
    return (*PYTHON_INPUTS, "packages/core/assets", "packages/setup/assets")


def kinex_version(source):
    if python_kinex(source):
        import tomllib
        return tomllib.loads((source / "pyproject.toml").read_text())["project"]["version"]
    from .io import read_json
    return read_json(source / "package.json").get("version")


def copy_inputs(source, destination, names, *, dereference=False):
    """Copy explicit source inputs, including local edits, excluding generated state."""
    source, destination = Path(source).resolve(), Path(destination)

    def copy(entry, ancestors=()):
        relative = entry.relative_to(source)
        if any(p in {"__pycache__", "build", "dist", "node_modules", ".venv", ".git"}
               or p.endswith(".egg-info") for p in relative.parts) or entry.suffix == ".pyc":
            return
        resolved = entry.resolve()
        if entry.is_symlink() and not (dereference and resolved.is_relative_to(source)):
            raise ValueError(f"Companion source must not contain links: {entry}")
        output = destination / relative
        if entry.is_dir():
            if resolved in ancestors:
                raise ValueError(f"Companion source contains a directory cycle: {entry}")
            output.mkdir(parents=True, exist_ok=True)
            for child in sorted(entry.iterdir()):
                copy(child, (*ancestors, resolved))
        elif entry.is_file():
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(entry, output)

    for name in names:
        origin = source / name
        if not origin.exists():
            continue
        copy(origin)


def link_source(source, destination, required):
    """Link destination to the companion checkout, so preparation uses it as it is."""
    source, destination = Path(source).resolve(), Path(destination)
    if not all((source / name).is_file() for name in required):
        raise ValueError(f"Missing companion sources: {source}")
    if destination.is_symlink():
        if destination.resolve() == source:
            return destination
        destination.unlink()
    elif destination.exists():
        if any(destination.iterdir()):
            raise ValueError(f"{destination} is a snapshot from an earlier Kinex-Eval; remove it to use {source}")
        destination.rmdir()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.symlink_to(source, target_is_directory=True)
    return destination


def freeze_kinex(source, directory, *, ref=None):
    """Freeze a Git revision or the current workspace without switching branches."""
    source, directory = Path(source).resolve(), Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    commit = (subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "--verify", f"{ref}^{{commit}}"], text=True
    ).strip() if ref else revision(source))
    with tempfile.TemporaryDirectory(prefix=".freeze-", dir=directory) as temporary:
        temporary = Path(temporary)
        origin = source
        if ref:
            archive = temporary / "source.tar"
            with archive.open("wb") as stream:
                subprocess.run(["git", "-C", str(source), "archive", commit], stdout=stream, check=True)
            origin = temporary / "checkout"
            with tarfile.open(archive) as stream:
                stream.extractall(origin, filter="data")
        snapshot = temporary / "snapshot"
        copy_inputs(origin, snapshot, kinex_inputs(origin))
        write_json(snapshot / ".kinex-eval-source.json",
                   {"revision": commit, "ref": ref, "mode": "git" if ref else "workspace"})
        target = directory / "kinex"
        if target.exists():
            shutil.rmtree(target)
        snapshot.rename(target)
        return target

