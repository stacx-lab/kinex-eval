"""Publication checks cover archived secrets and public-byte integrity."""

import importlib.util
import io
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

PATH = Path(__file__).resolve().parents[1] / ".agents/skills/publish-rlebench-eval/scripts/hf_publication.py"
SPEC = importlib.util.spec_from_file_location("publication_checks", PATH)
publication = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(publication)


def base(root):
    (root / "data.json").write_text(json.dumps({"complete": True, "episodes": [
        {"id": "t05-kinex-episode_01", "links": {"verdict": "verdict.json"}}]}))
    (root / "verdict.json").write_text('{"success":false,"valid":true}')


def test_publication_integrity_detects_changed_or_extra_bytes(tmp_path):
    base(tmp_path)
    publication.manifest(tmp_path)
    assert publication.validate(tmp_path)["passed"]
    (tmp_path / "verdict.json").write_text('{"success":true,"valid":true}')
    with pytest.raises(ValueError, match="Hash/size differs"):
        publication.validate(tmp_path)
    publication.manifest(tmp_path)
    (tmp_path / "unlisted.txt").touch()
    with pytest.raises(ValueError, match="Manifest file set"):
        publication.validate(tmp_path)


@pytest.mark.parametrize("name,raw", [("nested/model.mjb", b"binary"),
    ("memos/account.txt", b'"refresh_token":"' + b"x" * 24 + b'"')])
def test_publication_rejects_excluded_or_secret_archive_members(tmp_path, name, raw):
    base(tmp_path)
    with tarfile.open(tmp_path / "workspace.tar.gz", "w:gz") as bundle:
        info = tarfile.TarInfo(name)
        info.size = len(raw)
        bundle.addfile(info, io.BytesIO(raw))
    publication.manifest(tmp_path)
    with pytest.raises(ValueError, match="Excluded native file|Potential credential"):
        publication.validate(tmp_path)


def test_hub_lfs_reconciliation_only_accepts_known_appended_rules(tmp_path, monkeypatch):
    import huggingface_hub

    root = tmp_path / "staged"
    root.mkdir()
    base(root)
    (root / ".gitattributes").write_text("*.mp4 filter=lfs diff=lfs merge=lfs -text\n")
    publication.manifest(root)
    remote = tmp_path / "remote-attributes"
    remote.write_text((root / ".gitattributes").read_text() + "verdict.json filter=lfs diff=lfs merge=lfs -text\n")
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", lambda *a, **kw: str(remote))
    commits = []

    def commit(*args, **kwargs):
        commits.append(kwargs)
        return SimpleNamespace(oid="updated")

    prior = {"head": "original"}
    publication.reconcile_hub_attributes(SimpleNamespace(create_commit=commit), "org/repo", "dataset", root, prior)
    assert prior["head"] == "updated" and publication.validate(root)["passed"]
    assert commits[0]["parent_commit"] == "original"
    remote.write_text((root / ".gitattributes").read_text() + "unrelated.json filter=lfs diff=lfs merge=lfs -text\n")
    with pytest.raises(ValueError, match="Unexpected Hub LFS"):
        publication.reconcile_hub_attributes(SimpleNamespace(create_commit=commit), "org/repo", "dataset", root, prior)
