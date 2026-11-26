import json
import subprocess

import pytest

from kinex_eval import artifacts
from kinex_eval.cli import parser
from kinex_eval.io import write_json


@pytest.fixture
def owned(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    third_party = root / "third_party/kinex-sim"
    third_party.mkdir(parents=True)
    (third_party / "keep").write_bytes(b"preserve exactly")
    (root / "jobs").mkdir()
    (root / "jobs/result.json").write_text("evidence")
    outputs = [artifacts.track_output(root, "task01", root / ".local/prepared/task01"),
               artifacts.track_output(root, "task01", tmp_path / "custom-output")]
    for path in outputs:
        (path / "generated").write_text("artifact")
    other = artifacts.track_output(root, "task02", root / ".local/prepared/task02")
    image = {"Id": "sha256:" + "a" * 64,
             "RepoTags": [artifacts.image_prefix(root, "task01") + "sim:fixture"],
             "Config": {"Labels": artifacts.image_labels(root, "task01")}}
    calls = []

    def docker(*args):
        calls.append(args)
        if args[:2] == ("image", "ls"):
            for key, value in artifacts.image_labels(root, "task01").items():
                assert f"label={key}={value}" in args
            return image["Id"] if image else ""
        if args[:2] == ("image", "inspect"):
            return json.dumps([image])
        if args[:2] == ("image", "rm"):
            image.clear()
        return ""

    monkeypatch.setattr(artifacts, "docker", docker)
    return root, outputs, other, image, calls


def test_clean_removes_all_owned_outputs_and_images_but_preserves_dependencies(owned):
    root, outputs, other, image, calls = owned
    tag = image["RepoTags"][0]
    result = artifacts.clean(root, "task01")
    assert result["images"] == [tag]
    assert all(not path.exists() for path in outputs)
    assert (root / "third_party/kinex-sim/keep").read_bytes() == b"preserve exactly"
    assert (root / "jobs/result.json").read_text() == "evidence"
    assert other.is_dir()
    assert artifacts.registry(root, "task02").is_file()
    assert ("image", "rm", tag) in calls
    assert not any("--force" in call or "prune" in call for call in calls)
    assert artifacts.clean(root, "task01")["outputs"] == []
    assert parser().parse_args(["clean", "task01", "--dry-run"]).dry_run


def test_clean_dry_run_keeps_files_and_images(owned):
    root, outputs, _, image, calls = owned
    result = artifacts.clean(root, "task01", dry_run=True)
    assert result["outputs"] == sorted(map(str, outputs))
    assert image and all(path.exists() for path in outputs)
    assert not any(call[:2] == ("image", "rm") for call in calls)


def test_docker_failure_keeps_outputs_for_retry(owned, monkeypatch):
    root, outputs, _, _, _ = owned
    original = artifacts.docker

    def fail(*args):
        if args[:2] == ("image", "rm"):
            raise subprocess.CalledProcessError(1, args)
        return original(*args)

    monkeypatch.setattr(artifacts, "docker", fail)
    with pytest.raises(subprocess.CalledProcessError):
        artifacts.clean(root, "task01")
    assert all(path.exists() for path in outputs)
    assert artifacts.registry(root, "task01").exists()


@pytest.mark.parametrize("target", ["third_party", "third_party/kinex-sim", "jobs", ".local/state"])
def test_output_cannot_be_inside_protected_trees(tmp_path, target):
    with pytest.raises(ValueError, match="protected|outside"):
        artifacts.track_output(tmp_path, "task01", tmp_path / target)


def test_cleanup_rejects_tampered_registry_and_symlinked_outputs(owned):
    root, outputs, _, _, _ = owned
    record = artifacts.registry(root, "task01")
    write_json(record, {**artifacts.owner(root, "task01"), "outputs": [str(root / "third_party")]})
    with pytest.raises(ValueError, match="protected"):
        artifacts.clean(root, "task01")
    link = root / "link"
    link.symlink_to(outputs[0], target_is_directory=True)
    write_json(record, {**artifacts.owner(root, "task01"), "outputs": [str(link)]})
    with pytest.raises(ValueError, match="symbolic link"):
        artifacts.clean(root, "task01")
    assert all(path.exists() for path in outputs)


def test_nested_outputs_cannot_cross_family_ownership(owned):
    root, outputs, _, _, _ = owned
    with pytest.raises(ValueError, match="overlaps"):
        artifacts.track_output(root, "task02", outputs[0] / "nested")


def test_running_container_blocks_cleanup_before_deletion(owned, monkeypatch):
    root, outputs, _, _, calls = owned
    original = artifacts.docker
    monkeypatch.setattr(artifacts, "docker", lambda *args: "container" if args[0] == "ps" else original(*args))
    with pytest.raises(ValueError, match="still used"):
        artifacts.clean(root, "task01")
    assert all(path.exists() for path in outputs)
    assert not any(call[:2] == ("image", "rm") for call in calls)


def test_unrelated_image_tags_are_preserved(owned):
    root, _, _, image, calls = owned
    identifier = image["Id"]
    owned_tag = image["RepoTags"][0]
    image["RepoTags"].append("another-project/keep:latest")
    result = artifacts.clean(root, "task01")
    assert result["retained_shared_images"] == [identifier]
    assert result["images"] == [owned_tag]
    assert ("image", "rm", "another-project/keep:latest") not in calls


def test_unowned_output_is_never_adopted(tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    keep = output / "important.txt"
    keep.write_text("user file")
    with pytest.raises(ValueError, match="not managed"):
        artifacts.track_output(tmp_path, "task01", output)
    assert keep.read_text() == "user file"
