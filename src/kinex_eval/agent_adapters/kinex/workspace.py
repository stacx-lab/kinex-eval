"""Kinex adapter-owned device projection, refreshed without erasing learned skills."""

import argparse
import shutil
from pathlib import Path

from kinex_eval.workspace import current_export

from .instructions import adapt_instruction

# What a kinex-sim rig or configuration ships into the workspace besides its profiles (kinex-sim's
# catalog.robots.SHIPPED): its function library, saved programs and skills.
SHIPPED = ("lib", "programs", "skills")


def move_resources(source, target):
    """Project default resource directories without replacing learned files."""
    if not source.exists():
        return
    if not target.exists():
        # Overlay-backed container images may reject renaming a lower-layer
        # directory with EXDEV. Preserve the same move semantics across mounts.
        shutil.move(source, target)
    elif source.is_dir() and target.is_dir() and not source.is_symlink() and not target.is_symlink():
        for child in source.iterdir():
            move_resources(child, target / child.name)
        source.rmdir()
    else:
        raise FileExistsError(f"Cannot move {source}: {target} already exists")


def remove_generated(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


def prepare(public="/run/kinex-eval/public", workspace="/workspace"):
    info, source = current_export(public)
    workspace = Path(workspace)
    root = workspace / ".kinex"
    root.mkdir(parents=True, exist_ok=True)
    for name in ("tools", "skills", "memos"):
        move_resources(workspace / name, root / name)
        (root / name).mkdir(exist_ok=True)
    for name in ("devices", "workspace.yaml", "kinex.json"):
        remove_generated(root / name)
        origin = source / ".kinex" / name
        if origin.is_dir():
            shutil.copytree(origin, root / name)
        else:
            shutil.copy2(origin, root / name)
    for name in SHIPPED:
        shipped = source / ".kinex" / name
        for path in sorted(shipped.rglob("*")) if shipped.is_dir() else ():
            target = root / name / path.relative_to(shipped)
            if path.is_dir() or target.exists() or target.is_symlink():
                continue  # a file the agent saved under the same name is kept
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    shutil.copy2(source / "harness.md", workspace / "harness.md")
    instruction = workspace / "instruction.md"
    if instruction.is_file():
        # Harbor uploads public files with the host UID. Replace the generated
        # instruction from our writable workspace instead of opening it in place.
        replacement = workspace / ".ros-instruction.md"
        replacement.write_text(adapt_instruction(instruction.read_text()))
        replacement.replace(instruction)
    return info

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", default="/run/kinex-eval/public")
    parser.add_argument("--workspace", default="/workspace")
    args = parser.parse_args()
    prepare(args.public, args.workspace)
