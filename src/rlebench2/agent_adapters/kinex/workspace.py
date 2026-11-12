"""Kinex adapter-owned device projection, refreshed without erasing learned skills."""

import argparse
import shutil
import tempfile
from pathlib import Path

from rlebench2.io import read_json
from rlebench2.workspace import current_export

from .instructions import adapt_instruction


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


def prepare(public="/run/rlebench/public", workspace="/workspace"):
    info, source = current_export(public)
    workspace = Path(workspace)
    root = workspace / ".kinex"
    root.mkdir(parents=True, exist_ok=True)
    for name in ("tools", "skills", "memos"):
        move_resources(workspace / name, root / name)
        (root / name).mkdir(exist_ok=True)
    if info.get("provider") == "rosbridge":
        for name in ("devices", "workspace.yaml", "kinex.json"):
            remove_generated(root / name)
            origin = source / ".kinex" / name
            if origin.is_dir():
                shutil.copytree(origin, root / name)
            else:
                shutil.copy2(origin, root / name)
        shutil.copy2(source / "harness.md", workspace / "harness.md")
        instruction = workspace / "instruction.md"
        if instruction.is_file():
            replacement = workspace / ".ros-instruction.md"
            replacement.write_text(adapt_instruction(instruction.read_text()))
            replacement.replace(instruction)
        return info
    if info.get("provider") == "robobridge":
        remove_generated(root / "devices")
        remove_generated(root / "workspace.yaml")
        shutil.copy2(source / "harness.md", workspace / "harness.md")
        instruction = workspace / "instruction.md"
        from .instructions import KINEX_SAVED_RESOURCES, SAVED_RESOURCES

        if instruction.is_file():
            replacement = workspace / ".native-instruction.md"
            replacement.write_text(instruction.read_text().replace(SAVED_RESOURCES, KINEX_SAVED_RESOURCES))
            replacement.replace(instruction)
        return info
    from roboenv.devices.export import export_devices

    remove_generated(workspace / "harness.md")
    devices = root / "devices"
    remove_generated(devices)
    export_devices(read_json(source / "devices.json"), devices,
                   read_json(source / "connection.json"), resources=source / "device-resources")
    shutil.copy2(source / "workspace.yaml", root / "workspace.yaml")
    instruction = workspace / "instruction.md"
    if instruction.is_file():
        adapted = adapt_instruction(instruction.read_text())
        # Harbor uploads public files with the host UID. Replace the generated
        # instruction from our writable workspace instead of opening it in place.
        with tempfile.TemporaryDirectory(prefix=".kinex-instruction-", dir=workspace) as temporary:
            replacement = Path(temporary) / "instruction.md"
            replacement.write_text(adapted)
            replacement.replace(instruction)
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", default="/run/rlebench/public")
    parser.add_argument("--workspace", default="/workspace")
    args = parser.parse_args()
    prepare(args.public, args.workspace)
