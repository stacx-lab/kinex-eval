"""Stage companion sources locally without copying native depots or user state."""

import argparse
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from .io import digest, identity, read_json, revision, write_json

ROBOENV_INPUTS = (
    "pyproject.toml", "README.md", "src", "runtime/pyproject.toml", "runtime/README.md",
    "runtime/src", "runtime/environments.json", "runtime/locks", "catalog",
    "upstreams.lock.json", "third_party/patches", "docs/validation",
)
ROBOBRIDGE_INPUTS = (
    "pyproject.toml", "README.md", "src", "runtime/pyproject.toml", "runtime/README.md",
    "runtime/src", "runtime/environments.json", "runtime/locks", "catalog",
    "upstreams.lock.json", "third_party/patches",
)

KINEX_METADATA = ("LICENSE", "THIRD_PARTY_NOTICES.txt")
KINEX_INPUTS = (
    "package.json", "package-lock.json", ".nvmrc", "tsconfig.json", "VERSION",
    "src", "packages/core", "packages/setup",
    "script", "assets", "bin", *KINEX_METADATA,
)


def copy_inputs(source, destination, names):
    """Copy explicit source inputs, including local edits, excluding generated state."""
    source, destination = Path(source).resolve(), Path(destination)
    for name in names:
        origin, target = source / name, destination / name
        if not origin.exists():
            continue
        entries = sorted(origin.rglob("*")) if origin.is_dir() else [origin]
        for entry in entries:
            relative = entry.relative_to(source)
            if any(p in {"__pycache__", "build", "dist", "node_modules", ".venv", ".git"}
                   or p.endswith(".egg-info")
                   for p in relative.parts) or entry.suffix == ".pyc":
                continue
            if entry.is_symlink():
                raise ValueError(f"Companion source must not contain links: {entry}")
            if entry.is_file():
                output = destination / relative
                output.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(entry, output)
        if origin.is_dir():
            target.mkdir(parents=True, exist_ok=True)


def stage_source(source, destination, names, required):
    """Reuse populated directories or links; publish new snapshots atomically."""
    destination = Path(destination)
    if destination.exists() and any(destination.iterdir()):
        if not all((destination / name).is_file() for name in required):
            raise ValueError(f"Incomplete companion at {destination}; repair it or move it aside")
        print(f"[prepare] Reusing {destination}", file=sys.stderr)
        return destination
    source = Path(source).resolve()
    if not all((source / name).is_file() for name in required):
        raise ValueError(f"Missing companion sources: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".source-", dir=destination.parent) as temporary:
        snapshot = Path(temporary) / "snapshot"
        copy_inputs(source, snapshot, names)
        write_json(snapshot / ".rlebench-source.json", {"source": str(source), "revision": revision(source)})
        if destination.exists():
            destination.rmdir()  # Only an empty directory may be replaced.
        snapshot.rename(destination)
    return destination


def companions(root, roboenv, kinex):
    root = Path(root) / "third_party"
    return (
        stage_source(roboenv, root / "RoboEnv", ROBOENV_INPUTS,
                     ("pyproject.toml", "runtime/pyproject.toml", "upstreams.lock.json")),
        stage_source(kinex, root / "kinex", KINEX_INPUTS,
                     ("package.json", "package-lock.json", ".nvmrc", "packages/core/package.json")),
    )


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
        copy_inputs(origin, snapshot, KINEX_INPUTS)
        files = {p.relative_to(snapshot).as_posix(): digest(p)
                 for p in sorted(snapshot.rglob("*")) if p.is_file()}
        provenance = {"revision": commit, "ref": ref, "mode": "git" if ref else "workspace",
                      "content_sha256": identity(files), "files": files}
        target = directory / identity(provenance)
        if target.exists():
            verified = temporary / "verified"
            copy_inputs(target, verified, KINEX_INPUTS)
            actual = {p.relative_to(verified).as_posix(): digest(p)
                      for p in sorted(verified.rglob("*")) if p.is_file()}
            if (read_json(target / ".rlebench-source.json") != provenance
                    or actual != files):
                raise ValueError(f"Frozen source changed: {target}")
        else:
            write_json(snapshot / ".rlebench-source.json", provenance)
            snapshot.rename(target)
        return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--roboenv", type=Path, default=Path("../RoboEnv"))
    parser.add_argument("--robobridge", type=Path, default=Path("../robobridge"))
    parser.add_argument("--kinex", type=Path, default=Path("../kinex"))
    args = parser.parse_args()
    companions(args.repo, args.roboenv, args.kinex)
    stage_source(args.robobridge, args.repo / "third_party/robobridge", ROBOBRIDGE_INPUTS,
                 ("pyproject.toml", "runtime/pyproject.toml", "upstreams.lock.json"))
