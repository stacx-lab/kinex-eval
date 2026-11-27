"""Track disposable family outputs separately from persistent companion sources."""

import contextlib
import fcntl
import json
import shutil
import subprocess
from pathlib import Path

from .io import identity, read_json, write_json

MARKER = ".kinex-eval-owned.json"


def owner(root, family):
    return {"repository": identity(str(Path(root).resolve())), "family": family}


def image_labels(root, family):
    return {f"org.kinex-eval.{key}": value for key, value in owner(root, family).items()}


def image_prefix(root, family):
    return f"kinex-eval-{owner(root, family)['repository'][:12]}-{family}-"


def registry(root, family):
    return Path(root) / ".local/state" / f"{family}.json"


@contextlib.contextmanager
def operation_lock(root):
    path = Path(root) / ".local/state/operations.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def output_path(root, path):
    root, path = Path(root).resolve(), Path(path).absolute()
    # Refuse symlinked output trees, including a symlink in a parent component.
    for part in (path, *path.parents):
        if part.resolve() == root:
            break
        if part.is_symlink():
            raise ValueError(f"Output path contains a symbolic link: {path}")
    path = path.resolve()
    if path == root / "tasks" or path.parent == root / "tasks":
        raise ValueError("Output must not replace authored task-family directories")
    for protected in (root, root / "third_party", root / "jobs", root / ".local/state"):
        if path == protected or protected.is_relative_to(path):
            raise ValueError(f"Output would contain protected repository state: {path}")
        if protected != root and path.is_relative_to(protected):
            raise ValueError(f"Output must be outside {protected}")
    return path


def track_output(root, family, path, *, create=True):
    """Only adopt empty directories or directories already owned by this family."""
    path = output_path(root, path)
    ownership = owner(root, family)
    marker = path / MARKER
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        if not marker.is_file() or marker.is_symlink() or read_json(marker) != ownership:
            raise ValueError(f"Output is not managed by {family}: {path}; choose an empty directory")
    for other in (Path(root) / ".local/state").glob("*.json"):
        for output in read_json(other).get("outputs", []):
            existing = Path(output).resolve()
            if path == existing and other == registry(root, family):
                continue
            if path.is_relative_to(existing) or existing.is_relative_to(path):
                raise ValueError(f"Output overlaps a managed output: {existing}")
    record_path = registry(root, family)
    record = read_json(record_path) if record_path.exists() else {**ownership, "outputs": []}
    if any(record.get(key) != value for key, value in ownership.items()):
        raise ValueError("Artifact registry ownership mismatch")
    record["outputs"] = sorted(set(record["outputs"]) | {str(path)})
    write_json(record_path, record)
    if create:
        path.mkdir(parents=True, exist_ok=True)
        write_json(marker, ownership)
    return path


def docker(*arguments):
    return subprocess.check_output(["docker", *arguments], text=True).strip()


def clean(root, family, *, dry_run=False):
    """Remove only recorded output trees and family-labeled images, without forcing."""
    root = Path(root).resolve()
    with operation_lock(root):
        ownership = owner(root, family)
        record_path = registry(root, family)
        record = read_json(record_path) if record_path.exists() else {**ownership, "outputs": []}
        if any(record.get(key) != value for key, value in ownership.items()):
            raise ValueError("Artifact registry ownership mismatch")
        paths = []
        for raw in record["outputs"]:
            path = output_path(root, raw)
            if not path.exists():
                continue
            marker = path / MARKER
            if marker.is_symlink() or not marker.is_file() or read_json(marker) != ownership:
                raise ValueError(f"Refusing to remove output without matching ownership: {path}")
            paths.append(path)
        labels = image_labels(root, family)
        filters = [item for key, value in labels.items() for item in ("--filter", f"label={key}={value}")]
        ids = sorted(set(docker("image", "ls", "--no-trunc", "--format", "{{.ID}}", *filters).splitlines()))
        images = json.loads(docker("image", "inspect", *ids)) if ids else []
        removals, shared = [], []
        for image in images:
            actual = image.get("Config", {}).get("Labels") or {}
            if any(actual.get(key) != value for key, value in labels.items()):
                raise ValueError("Docker image ownership changed during cleanup")
            tags = image.get("RepoTags") or []
            own_tags = [tag for tag in tags if tag.startswith(image_prefix(root, family))]
            if set(tags) - set(own_tags):
                shared.append(image["Id"])
                removals.extend(own_tags)  # Keep images also named by somebody else.
            else:
                removals.extend(own_tags or [image["Id"]])
                if not dry_run and docker("ps", "-aq", "--filter", f"ancestor={image['Id']}"):
                    raise ValueError(f"Image {image['Id']} is still used by a container; remove that container first")
        result = {"family": family, "dry_run": dry_run, "outputs": list(map(str, paths)),
                  "images": removals, "retained_shared_images": shared}
        if dry_run:
            return result
        # Keep the registry and output trees if Docker fails, so cleanup is retryable.
        for reference in removals:
            docker("image", "rm", reference)
        for path in sorted(paths, key=lambda p: len(p.parts), reverse=True):
            if path.exists():
                shutil.rmtree(path)
        record_path.unlink(missing_ok=True)
        return result
