"""Supplementary episode artifacts; never changes benchmark scoring or sharing."""

import hashlib
import signal
import tarfile
from pathlib import Path

from kinex_eval.io import read_json, write_json
from kinex_eval.workspace import SHIPPED

# Harness-generated inputs, and the places the agent may write (where kinex-sim also ships its library,
# programs and skills). Each recorded file is classed against the episode's export.
PUBLIC_INPUTS = ("instruction.md", "harness.md", ".kinex/workspace.yaml", ".kinex/devices",
                 ".kinex/kinex.json")
WRITABLE = ("tools", "skills", "memos", *(f".kinex/{name}" for name in ("tools", "memos", *SHIPPED)))


def snapshot(workspace, output, previous, *, shipped=None):
    """Archive the episode workspace and class each file.

    shipped is {path: sha256} of what the episode's owner export shipped (workspace.shipped_files); a file that
    still matches it is "shipped", any other file in a writable place is "agent", and the rest are "input".
    Without it (no export to compare) nothing is classed as shipped and the report says so."""
    workspace, output, previous = Path(workspace), Path(output), Path(previous)
    output.mkdir(parents=True, exist_ok=True)
    files, skipped = {}, []
    with tarfile.open(output / "workspace.tar.gz", "w:gz") as archive:
        for name in (*PUBLIC_INPUTS, *WRITABLE):
            source = workspace / name
            entries = sorted(source.rglob("*")) if source.is_dir() and not source.is_symlink() else [source]
            for path in entries:
                relative = path.relative_to(workspace).as_posix()
                if path.is_symlink():
                    skipped.append(relative)
                    continue
                if not path.is_file() or any(parent.is_symlink() for parent in path.parents):
                    continue
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                origin = ("shipped" if (shipped or {}).get(relative) == digest
                          else "input" if name in PUBLIC_INPUTS else "agent")
                files[relative] = {"sha256": digest, "bytes": path.stat().st_size, "origin": origin}
                archive.add(path, arcname=relative, recursive=False)
    before = read_json(previous).get("files", {}) if previous.is_file() else {}
    report = {"schema": "kinex-eval/episode-workspace/2", "files": files,
              "scope": [*PUBLIC_INPUTS, *WRITABLE], "skipped_symlinks": skipped,
              "shipped_reference": shipped is not None,
              "shipped": sorted(k for k, v in files.items() if v["origin"] == "shipped"),
              "learned": sorted(k for k, v in files.items() if v["origin"] == "agent"),
              "added": sorted(files.keys() - before.keys()),
              "removed": sorted(before.keys() - files.keys()),
              "modified": sorted(k for k in files.keys() & before.keys()
                                 if files[k]["sha256"] != before[k]["sha256"])}
    write_json(output / "workspace.json", report)
    write_json(previous, report)
    return report


def recording_status(evidence, *, required_views=()):
    """Report spectator products without interpreting them as replay evidence."""
    from .task_harness.sim_recording import recording_status as sim_recording_status

    return sim_recording_status(Path(evidence) / "recording", required_views=required_views)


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
