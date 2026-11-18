"""Supplementary episode artifacts; never changes benchmark scoring or sharing."""

import hashlib
import signal
import tarfile
from pathlib import Path

from rlebench2.io import read_json, write_json

PUBLIC_INPUTS = ("instruction.md", "harness.md", ".kinex/workspace.yaml", ".kinex/devices",
                 ".kinex/kinex.json")
LEARNED = ("tools", "skills", "memos", ".kinex/tools", ".kinex/skills", ".kinex/memos")


def snapshot(workspace, output, previous):
    workspace, output, previous = Path(workspace), Path(output), Path(previous)
    output.mkdir(parents=True, exist_ok=True)
    files, skipped = {}, []
    with tarfile.open(output / "workspace.tar.gz", "w:gz") as archive:
        for name in (*PUBLIC_INPUTS, *LEARNED):
            source = workspace / name
            entries = sorted(source.rglob("*")) if source.is_dir() and not source.is_symlink() else [source]
            for path in entries:
                relative = path.relative_to(workspace).as_posix()
                if path.is_symlink():
                    skipped.append(relative)
                    continue
                if not path.is_file() or any(parent.is_symlink() for parent in path.parents):
                    continue
                files[relative] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                                   "bytes": path.stat().st_size}
                archive.add(path, arcname=relative, recursive=False)
    before = read_json(previous).get("files", {}) if previous.is_file() else {}
    report = {"schema": "rlebench/episode-workspace/1", "files": files,
              "scope": [*PUBLIC_INPUTS, *LEARNED], "skipped_symlinks": skipped,
              "added": sorted(files.keys() - before.keys()),
              "removed": sorted(before.keys() - files.keys()),
              "modified": sorted(k for k in files.keys() & before.keys() if files[k] != before[k])}
    write_json(output / "workspace.json", report)
    write_json(previous, report)
    return report


def recording_status(evidence, *, required_views=()):
    """Report spectator products without interpreting them as replay evidence."""
    from .task_harness.ros_recording import recording_status as ros_recording_status

    return ros_recording_status(Path(evidence) / "recording", required_views=required_views)


def export_evidence(evidence, output, *, recording=False, required_views=(), timeout=300):
    """Bound optional artifact work after the verifier has saved its verdict.

    Called by the Linux verifier's main thread. A partial archive is retained
    on failure; only a fully closed archive receives the final filename.
    """
    evidence, output = Path(evidence), Path(output)
    result = {"recording": {"enabled": recording},
              "evidence": {"complete": False, "path": "evidence.tar.gz"}}

    def expired(*_):
        raise TimeoutError(f"Evidence export exceeded {timeout:g} seconds")

    def include(member):
        parts = Path(member.name).parts
        omitted = {"cache", "data", "tmp"} | ({"recording"} if not recording else set())
        # Worker caches, application data and temporary links are not episode evidence.
        if member.issym() or (parts[:2] == ("episode", "evidence")
                             and len(parts) > 2 and parts[2] in omitted):
            return None
        return member

    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        if recording:
            result["recording"]["complete"] = False
        pending = output / "evidence.tar.gz.partial"
        with tarfile.open(pending, "w:gz", compresslevel=1) as archive:
            archive.add(evidence, arcname="episode", filter=include)
        pending.rename(output / "evidence.tar.gz")
        result["evidence"]["complete"] = True
        if recording:
            # Validate media last: its deadline must not prevent exporting owner evidence.
            try:
                result["recording"].update(recording_status(evidence / "evidence", required_views=required_views))
            except Exception as exc:
                result["recording"].update(complete=False, error=f"{type(exc).__name__}: {exc}")
    except Exception as exc:
        result["evidence"]["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    return result
