"""Prepare the default coding-agent workspace, independently of the agent adapter."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

from .io import read_json

# What a kinex-sim rig or configuration ships into an episode's .kinex/ besides its profiles (kinex-sim's
# catalog.robots.SHIPPED): its function library, saved programs and skills.
SHIPPED = ("lib", "programs", "skills")


def shipped_files(export):
    """{workspace path: sha256} of everything an episode export ships under .kinex/<SHIPPED>."""
    files = {}
    for name in SHIPPED:
        root = Path(export) / ".kinex" / name
        for path in sorted(root.rglob("*")) if root.is_dir() else ():
            if path.is_file() and not path.is_symlink():
                files[path.relative_to(export).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def current_export(public):
    public = Path(public)
    info = read_json(public / "current.json")
    directory = public / info["directory"]
    if directory.parent != public or directory.is_symlink():
        raise ValueError("Invalid episode export directory")
    return info, directory


def prepare(public, workspace):
    workspace = Path(workspace)
    info, source = current_export(public)
    workspace.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / "harness.md", workspace / "harness.md")
    if (source / "instruction.json").is_file():
        # Harbor's copied files may be root-owned; replace through the workspace directory.
        target = workspace / ".resolved-instruction.md"
        target.write_text(read_json(source / "instruction.json")["prompt"])
        target.replace(workspace / "instruction.md")
    for name in ("memos", "tools", "skills"):
        (workspace / name).mkdir(exist_ok=True)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", default="/run/kinex-eval/public")
    parser.add_argument("--workspace", default="/workspace")
    parser.add_argument("--instruction", action="store_true", help="Read the current public instruction export")
    args = parser.parse_args()
    if args.instruction:
        _, source = current_export(args.public)
        print(json.dumps(read_json(source / "instruction.json")))
    else:
        prepare(args.public, args.workspace)


if __name__ == "__main__":
    main()
