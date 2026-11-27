"""Prepare the default coding-agent workspace, independently of the agent adapter."""

import argparse
import json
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
