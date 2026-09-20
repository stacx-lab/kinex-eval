"""Validate, upload and verify curated RLE-Bench publication trees."""

import argparse
import hashlib
import io
import json
import re
import tarfile
from pathlib import Path

FORBIDDEN = {"model.mjb", "states.f64", "auth.json", "evidence.tar.gz", "evidence-light.tar.gz"}
SECRET = re.compile(rb'(?:sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{24,}|hf_[A-Za-z0-9]{24,}|'
                    rb'"(?:access_token|refresh_token|client_secret)"\s*:\s*"[^"\s]{16,}")')


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".pending")
    temp.write_text(json.dumps(data, indent=2) + "\n")
    temp.replace(path)


def inventory(root):
    result = {}
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            raise ValueError(f"Publication symlink: {p.relative_to(root)}")
        if p.is_file() and ".cache" not in p.relative_to(root).parts:
            result[p.relative_to(root).as_posix()] = p
    return result


def manifest(root):
    files = {n: {"sha256": digest(p), "bytes": p.stat().st_size}
             for n, p in inventory(root).items() if n not in {"manifest.json", "publication-manifest.json"}}
    write(root / "manifest.json", {n: v["sha256"] for n, v in files.items()})
    p = root / "manifest.json"
    files[p.name] = {"sha256": digest(p), "bytes": p.stat().st_size}
    write(root / "publication-manifest.json", {"schema": "rlebench/publication-manifest/1", "files": files})


def check_bytes(name, raw):
    if Path(name).name in FORBIDDEN or re.fullmatch(r"camera_\d+\.mp4", Path(name).name):
        raise ValueError(f"Excluded native file: {name}")
    if Path(name).suffix in {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".pgm"}:
        return
    if SECRET.search(raw):
        raise ValueError(f"Potential credential in {name}; inspect locally without printing its content")
    if (b"/" + b"nethome/") in raw or (b"/net/" + b"csefiles/") in raw:
        raise ValueError(f"Host-local path in {name}")


def validate(root):
    files = inventory(root)
    expected = json.loads((root / "publication-manifest.json").read_text())["files"]
    if set(files) != set(expected) | {"publication-manifest.json"}:
        raise ValueError("Manifest file set differs")
    for name, p in files.items():
        raw = p.read_bytes()
        if name in expected and (hashlib.sha256(raw).hexdigest() != expected[name]["sha256"]
                                 or len(raw) != expected[name]["bytes"]):
            raise ValueError(f"Hash/size differs: {name}")
        if name.endswith(".tar.gz"):
            with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
                for member in archive:
                    if member.name.startswith("/") or ".." in Path(member.name).parts or not (member.isfile() or member.isdir()):
                        raise ValueError(f"Unsafe archive member in {name}")
                    check_bytes(member.name, archive.extractfile(member).read() if member.isfile() else b"")
        else:
            check_bytes(name, raw)
    data = json.loads((root / "data.json").read_text())
    ids = [row["id"] for row in data["episodes"]]
    if not data.get("complete") or len(ids) != len(set(ids)):
        raise ValueError("Incomplete or duplicated episode index")
    for row in data["episodes"]:
        for value in [*row["links"].values(), *[r["file"] for r in row.get("resources", [])]]:
            for link in value if isinstance(value, list) else [value]:
                if link.startswith("https://"):
                    continue
                if link.startswith("/") or ".." in Path(link).parts or link not in files:
                    raise ValueError(f"Invalid episode link: {link}")
    return {"passed": True, "files": len(files), "bytes": sum(p.stat().st_size for p in files.values()),
            "episodes": len(ids)}


def verify_remote(api, repo, typ, root):
    info = api.repo_info(repo, repo_type=typ, files_metadata=True)
    remote = {p.rfilename: p for p in info.siblings}
    local = inventory(root)
    if set(remote) != set(local):
        raise ValueError(f"Remote file set differs: {typ}")
    for name, p in local.items():
        raw, meta = p.read_bytes(), remote[name]
        actual = hashlib.sha256(raw).hexdigest() if meta.lfs else hashlib.sha1(
            b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        expected = meta.lfs.sha256 if meta.lfs else meta.blob_id
        if actual != expected or meta.size != len(raw):
            raise ValueError(f"Remote content differs: {typ}/{name}")
    return {"sha": info.sha, "files": len(remote), "private": info.private,
            "host": getattr(info, "host", None), "bytes": sum(p.stat().st_size for p in local.values())}


def reconcile_hub_attributes(api, repo, typ, root, prior):
    """Accept only Hub-added LFS rules for files in this exact uploaded tree."""
    from huggingface_hub import CommitOperationAdd, hf_hub_download

    local = root / ".gitattributes"
    before = local.read_bytes()
    remote = Path(hf_hub_download(repo, ".gitattributes", repo_type=typ,
                                 revision=prior["head"])).read_bytes()
    if before == remote:
        return
    old_lines = before.decode().splitlines()
    lines = remote.decode().splitlines()
    if lines[:len(old_lines)] != old_lines:
        raise ValueError("Unexpected Hub attributes change")
    known = inventory(root)
    suffix = " filter=lfs diff=lfs merge=lfs -text"
    additions = [line for line in lines[len(old_lines):] if line]
    if not additions or any(not line.endswith(suffix) or line[:-len(suffix)] not in known for line in additions):
        raise ValueError("Unexpected Hub LFS rule; inspect before reconciling")
    local.write_bytes(remote)
    manifest(root)
    validate(root)
    result = api.create_commit(repo, repo_type=typ, parent_commit=prior["head"],
        operations=[CommitOperationAdd(path_in_repo=name, path_or_fileobj=root / name)
                    for name in ("manifest.json", "publication-manifest.json")],
        commit_message="Align publication hashes with Hub-managed LFS attributes")
    prior["hub_added_lfs_rules"] = additions
    prior["head"] = result.oid
    prior["manifest_sha256"] = digest(root / "publication-manifest.json")


def publish(args):
    from huggingface_hub import CommitOperationAdd, CommitOperationDelete, HfApi

    api = HfApi()
    api.whoami()  # Authenticated check; never print credentials.
    roots = {"dataset": args.dataset.resolve(), "space": args.space.resolve()}
    for root in roots.values():
        validate(root)
    if not json.loads(args.browser_receipt.read_text()).get("passed"):
        raise ValueError("Browser acceptance must pass before upload")
    if args.receipt.exists():
        receipt = json.loads(args.receipt.read_text())
        if receipt["repo_id"] != args.repo:
            raise ValueError("Receipt belongs to another repository")
    else:
        if any(api.repo_exists(args.repo, repo_type=t) for t in roots):
            raise ValueError("Target already exists without this publication's receipt; inspect instead of overwriting")
        receipt = {"repo_id": args.repo, "uploads": {}, "reference_repo": args.reference,
                   "reference_heads": {t: api.repo_info(args.reference, repo_type=t).sha for t in roots}
                   if args.reference else {}}
        write(args.receipt, receipt)
    for typ, root in roots.items():
        manifest_hash = digest(root / "publication-manifest.json")
        prior = receipt["uploads"].get(typ)
        if prior:
            if prior["manifest_sha256"] != manifest_hash:
                raise ValueError("Staged bytes changed after upload began")
            if api.repo_info(args.repo, repo_type=typ).sha != prior["head"]:
                raise ValueError("Remote changed outside this publication; inspect before resuming")
        else:
            api.create_repo(args.repo, repo_type=typ, private=False,
                            **({"space_sdk": "static"} if typ == "space" else {}))
            prior = {"manifest_sha256": manifest_hash, "head": api.repo_info(args.repo, repo_type=typ).sha,
                     "uploaded_files": [], "template_files": api.list_repo_files(args.repo, repo_type=typ)}
            receipt["uploads"][typ] = prior
            write(args.receipt, receipt)
        files = sorted(inventory(root).items(), key=lambda item: (
            item[0] in {"README.md", "data.json", "index.html", "manifest.json", "publication-manifest.json"}, item[0]))
        pending = [(n, p) for n, p in files if n not in set(prior["uploaded_files"])]
        for start in range(0, len(pending), 300):
            batch = pending[start:start + 300]
            print(json.dumps({"upload": typ, "files": len(batch), "remaining": len(pending) - start}), flush=True)
            result = api.create_commit(args.repo, repo_type=typ, parent_commit=prior["head"],
                operations=[CommitOperationAdd(path_in_repo=n, path_or_fileobj=p) for n, p in batch],
                commit_message=f"Publish {args.label} evaluation evidence", num_threads=8)
            prior["head"] = result.oid
            prior["uploaded_files"].extend(n for n, _ in batch)
            write(args.receipt, receipt)
        reconcile_hub_attributes(api, args.repo, typ, root, prior)
        write(args.receipt, receipt)
        extras = set(prior.get("template_files", [])) - set(inventory(root))
        if extras and not prior.get("template_cleaned"):
            commit = api.create_commit(args.repo, repo_type=typ, parent_commit=prior["head"],
                operations=[CommitOperationDelete(path_in_repo=n) for n in sorted(extras)],
                commit_message="Remove unused auto-generated publication template files")
            prior.update(head=commit.oid, template_cleaned=True)
            write(args.receipt, receipt)
        prior["verification"] = verify_remote(api, args.repo, typ, root)
        write(args.receipt, receipt)
    if args.reference:
        after = {t: api.repo_info(args.reference, repo_type=t).sha for t in roots}
        if after != receipt["reference_heads"]:
            raise ValueError("Reference publication changed during upload")
    receipt["passed"] = True
    write(args.receipt, receipt)
    print(json.dumps({t: v["verification"] for t, v in receipt["uploads"].items()}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("manifest", "validate"):
        p = sub.add_parser(command)
        p.add_argument("directory", type=Path)
    p = sub.add_parser("upload")
    p.add_argument("--dataset", type=Path, required=True)
    p.add_argument("--space", type=Path, required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--reference")
    p.add_argument("--browser-receipt", type=Path, required=True)
    p.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "upload":
        publish(args)
    elif args.command == "manifest":
        manifest(args.directory)
    else:
        print(json.dumps(validate(args.directory)))


if __name__ == "__main__":
    main()
