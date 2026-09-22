"""Versioned, owner-validated feedback and generated-workspace retention policy."""

import shutil
import tarfile
from pathlib import Path

from rlebench2.io import read_json, write_json


def previous_result(report):
    """Project the verified native result; never copy private owner detail/errors."""
    episode, steps, limit = report.get("episode"), report.get("steps"), report.get("step_limit")
    success, reason = report.get("success"), report.get("reason")
    if (report.get("valid") is not True or type(episode) is not int or episode < 1
            or type(success) is not bool or reason not in {"success", "step_limit", "stopped", "native_done"}
            or (reason == "success") != success or type(steps) is not int or steps < 0
            or (limit is not None and (type(limit) is not int or limit < steps))
            or (reason == "step_limit" and (limit is None or steps != limit))):
        raise ValueError("Only a validated native episode result can be shared")
    return {"schema": "rlebench/previous-episode-result/1", "previous_episode": episode,
            "valid": True, "success": success, "reason": reason,
            "used_native_steps": steps, "native_step_limit": limit}


def publish_previous_result(root, report):
    value = previous_result(report)
    public = Path(root) / "public"
    current = read_json(public / "current.json")
    expected = f"episode_{report['episode'] + 1:02d}"
    directory = public / expected
    if (current.get("episode") != report["episode"] + 1
            or current.get("directory") != expected or directory.is_symlink()
            or not directory.is_dir()):
        raise ValueError("Feedback must target the newly advanced owner episode")
    destination = directory / "previous-result.json"
    write_json(destination, value)
    destination.chmod(0o444)
    return destination


def reset_generated_workspace(workspace, marker, archive):
    """Clear only an explicitly marked disposable task workspace, without following links."""
    workspace, marker, archive = Path(workspace), Path(marker), Path(archive)
    ownership = read_json(marker)
    if (workspace.is_symlink() or not workspace.is_dir()
            or ownership != {"schema": "rlebench/generated-workspace/1",
                             "path": str(workspace.resolve())}):
        raise ValueError("Refusing to reset an unmarked generated workspace")
    if archive.resolve().is_relative_to(workspace.resolve()):
        raise ValueError("Workspace archive must be outside the reset directory")
    with tarfile.open(archive, "x:gz", dereference=False) as snapshot:
        snapshot.add(workspace, arcname="workspace")
    for entry in workspace.iterdir():
        if entry.is_symlink() or not entry.is_dir():
            entry.unlink()
        else:
            shutil.rmtree(entry)
