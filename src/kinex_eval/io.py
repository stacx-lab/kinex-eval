"""Small shared helpers for reproducible artifacts."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path


def command(argv, **kwargs):
    """Run a preparation command, keeping build output off the CLI's JSON stream."""
    print("[prepare] " + " ".join(map(str, argv)), file=sys.stderr, flush=True)
    return subprocess.run(list(map(str, argv)), check=True, stdout=sys.stderr, **kwargs)


def read_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    def invalid(value):
        raise ValueError(f"Non-finite JSON value: {value}")

    return json.loads(Path(path).read_text(), object_pairs_hook=unique, parse_constant=invalid)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")
    temporary.replace(path)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def revision(path):
    receipt = Path(path) / ".kinex-eval-source.json"
    if receipt.is_file():
        return read_json(receipt)["revision"]
    result = subprocess.run(["git", "-C", str(path), "rev-parse", "--verify", "HEAD"],
                            text=True, capture_output=True)
    if result.returncode and (Path(path) / ".git").exists():
        # A new companion may have no commit yet; build inputs retain content hashes.
        return "unborn"
    result.check_returncode()
    return result.stdout.strip()


def copy_public(source, destination):
    """Copy public catalog files without following links or copying Python caches."""
    import shutil

    source, destination = Path(source), Path(destination)
    if source.is_symlink():
        raise ValueError(f"Symbolic link is not an artifact: {source}")
    destination.mkdir(parents=True, exist_ok=True)
    for entry in sorted(source.iterdir()):
        if entry.name == "__pycache__" or entry.suffix == ".pyc":
            continue
        if entry.is_symlink():
            raise ValueError(f"Symbolic link is not an artifact: {entry}")
        target = destination / entry.name
        if entry.is_dir():
            copy_public(entry, target)
        elif entry.is_file():
            shutil.copy2(entry, target)
        else:
            raise ValueError(f"Unsupported artifact: {entry}")
