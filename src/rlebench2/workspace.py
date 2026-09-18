"""Prepare the default coding-agent workspace, independently of the agent adapter."""

import argparse
import shutil
from pathlib import Path

from .io import read_json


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
    for name in ("memos", "tools", "skills"):
        (workspace / name).mkdir(exist_ok=True)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", default="/run/rlebench/public")
    parser.add_argument("--workspace", default="/workspace")
    args = parser.parse_args()
    prepare(args.public, args.workspace)


if __name__ == "__main__":
    main()
