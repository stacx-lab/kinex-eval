import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from rlebench2 import prepare as preparation
from rlebench2 import vendor
from rlebench2.cli import parser
from rlebench2.io import read_json, write_json


def test_companion_snapshot_materializes_internal_device_directories(tmp_path):
    source = tmp_path / "source"
    devices = source / "catalog/robots/libero/devices"
    shared = source / "catalog/shared/world"
    shared.mkdir(parents=True)
    devices.mkdir(parents=True)
    (shared / "profile.yaml").write_text("operations: {wait: {endpoint: /world/wait}}")
    (devices / "world").symlink_to(shared, target_is_directory=True)
    target = tmp_path / "snapshot"
    vendor.copy_inputs(source, target, ("catalog",), dereference=True)
    exported = target / "catalog/robots/libero/devices/world"
    assert not exported.is_symlink()
    assert (exported / "profile.yaml").read_bytes() == (shared / "profile.yaml").read_bytes()
    (shared / "cycle").symlink_to(devices, target_is_directory=True)
    with pytest.raises(ValueError, match="directory cycle"):
        vendor.copy_inputs(source, tmp_path / "cycle", ("catalog",), dereference=True)


def test_kinex_git_and_workspace_snapshots_keep_dirty_branch_untouched(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    write_json(source / "package.json", {"version": "test"})
    (source / "src").mkdir()
    tracked = source / "src/runtime.ts"
    tracked.write_text("baseline")
    subprocess.run(["git", "-C", str(source), "add", "."], check=True)
    subprocess.run(["git", "-C", str(source), "-c", "user.name=Fixture", "-c",
                    "user.email=fixture@example.invalid", "commit", "-qm", "fixture"], check=True)
    tracked.write_text("improved")
    (source / "src/local.ts").write_text("untracked improvement")
    baseline = vendor.freeze_kinex(source, tmp_path / "frozen", ref="HEAD")
    improved = vendor.freeze_kinex(source, tmp_path / "frozen")
    assert (baseline / "src/runtime.ts").read_text() == "baseline"
    assert not (baseline / "src/local.ts").exists()
    assert (improved / "src/runtime.ts").read_text() == "improved"
    assert (improved / "src/local.ts").read_text() == "untracked improvement"
    assert tracked.read_text() == "improved"
    assert baseline != improved
    assert vendor.freeze_kinex(source, tmp_path / "frozen") == improved
    (improved / "src/runtime.ts").write_text("tampered")
    with pytest.raises(ValueError, match="Frozen source changed"):
        vendor.freeze_kinex(source, tmp_path / "frozen")


def test_prepared_variants_keep_separate_tasksets_and_cleanup(pipeline):
    from rlebench2.artifacts import clean

    first = run_pipeline(pipeline, variant="baseline")
    second = run_pipeline(pipeline, variant="improved")
    assert first["taskset"] != second["taskset"]
    assert first["kinex_source"]["mode"] == "workspace"
    assert (Path(first["taskset"]) / "01-fixture/task.toml").is_file()
    removed = clean(pipeline.root, "task01-baseline", dry_run=True)
    assert str(Path(second["taskset"])) not in str(removed)
    assert (pipeline.root / ".local/prepared/task01-improved/prepared.json").is_file()


@pytest.fixture
def pipeline(tmp_path, monkeypatch, family):
    root, project, kinex = (tmp_path / name for name in ("bench", "roboenv", "kinex"))
    for directory in (root, project, kinex):
        directory.mkdir()
        (directory / "pyproject.toml").write_text("# fixture\n")
    task = root / "tasks/task01"
    task.mkdir(parents=True)
    (task / "build.py").write_text("# family\n")
    (task / "manifest.yaml").write_text("# family\n")
    write_json(kinex / "package.json", {"engines": {"node": ">=22.19.0"}})
    (kinex / ".nvmrc").write_text("26.4.0\n")
    (kinex / "packages/core").mkdir(parents=True)
    write_json(kinex / "packages/core/package.json", {"name": "@kinex/core"})
    (kinex / "package-lock.json").write_text("fixture")
    (project / "runtime").mkdir()
    (project / "runtime/pyproject.toml").write_text("# runtime\n")
    (project / "upstreams.lock.json").write_text("{}")
    uv = tmp_path / "uv"
    uv.write_text("fixture")
    monkeypatch.setattr(preparation.shutil, "which", lambda _: str(uv))
    monkeypatch.setattr(preparation, "revision", lambda _: "revision")
    monkeypatch.setattr(preparation, "image_available", lambda _: True)
    monkeypatch.setattr(vendor, "revision", lambda _: "revision")
    calls = []

    def command(argv, **kwargs):
        argv = list(map(str, argv))
        calls.append(argv)
        if "build" in argv and "--wheel" in argv:
            source = Path(argv[-1])
            name = "roboenv_runtime" if source.name == "runtime" else (
                "roboenv" if source.name == "RoboEnv" else "rlebench2")
            destination = Path(argv[argv.index("--outdir") + 1])
            config = source / "pyproject.toml"
            (destination / f"{name}-0.1.0-py3-none-any.whl").write_text(
                name + (config.read_text() if config.exists() else "")
                + str(preparation.source_identity(source, ["src"])))
    def simulator(directory, **kwargs):
        calls.append(["build-simulator"])
        assert kwargs["project"] == root / "third_party/RoboEnv"
        write_json(directory / "deployment.json", {"image": "sha256:sim", "mounts": []})
        (directory / "source/tasks").mkdir(parents=True)
        (directory / "catalog").mkdir()
        return {"deployment": str(directory / "deployment.json"),
                "source": str(directory / "source/tasks"), "catalog": str(directory / "catalog")}

    def task_image(directory, **kwargs):
        calls.append(["build-task"])
        assert read_json(kwargs["deployment"])["image"] == "sha256:sim"
        write_json(directory / "deployment.json", {"image": "sha256:task", "mounts": []})
        return {"deployment": str(directory / "deployment.json")}

    def agent(directory, **kwargs):
        calls.append(["build-agent"])
        assert (kwargs["kinex"] / "package.json").is_file()
        assert "device_support" not in kwargs
        return {"agent_image": "sha256:agent"}

    def generate(config, source, catalog, deployment, destination, **kwargs):
        calls.append(["generate"])
        assert kwargs["agent_image"] == "sha256:agent"
        task = destination / "01-fixture"
        (task / "environment").mkdir(parents=True)
        (task / "tests").mkdir()
        (task / "task.toml").write_text('schema_version = "1.4"\n')
        (task / "instruction.md").write_text("fixture")
        (task / "tests/test.sh").write_text("#!/bin/sh\n")

    monkeypatch.setattr(preparation, "command", command)
    monkeypatch.setattr(preparation, "prepare_agent", agent)
    def definitions(directory, **kwargs):
        import shutil

        shutil.copytree(family.task_source(), directory / "source/tasks")
        return {"source": str(directory / "source/tasks")}

    module = SimpleNamespace(__file__=str(task / "build.py"),
                             configuration=family.configuration,
                             task_source=family.task_source, prepare_tasks=definitions,
                             prepare_simulator=simulator,
                             prepare_task_image=task_image, generate=generate)
    return SimpleNamespace(root=root, project=project, kinex=kinex, family=module,
                           calls=calls, out=root / ".local/prepared/task01")


def run_pipeline(pipeline, **kwargs):
    p = pipeline
    if not preparation.simulator_receipt(p.root, p.family).exists():
        preparation.prepare_simulator(p.root, p.family, p.project)
    return preparation.prepare(p.root, p.family, p.project, p.kinex, **kwargs)


def test_prepare_finishes_every_stage_and_family_runs_without_extra_paths(pipeline):
    value = run_pipeline(pipeline)
    assert value["ready"] is True
    assert not any("roboenv.cli.main" in call for call in pipeline.calls)
    for name in ("deployment", "sdk_wheel"):
        assert Path(value[name]).is_relative_to(pipeline.out)
    for name in ("catalog", "source"):
        assert Path(value[name]).is_relative_to(pipeline.root / ".local/simulators")
    assert Path(value["taskset"]) == pipeline.root / "generated/task01"
    assert not (pipeline.project / ".cache").exists()
    assert not Path(value["taskset"], "taskset.json").exists()
    assert ["build-agent"] in pipeline.calls
    target = preparation.resolve_target(pipeline.root, "task01")
    assert target == Path(value["taskset"])
    assert preparation.resolve_target(pipeline.root, pipeline.out) == target
    assert preparation.resolve_target(pipeline.root, "task01/01-fixture") == target / "01-fixture"
    assert preparation.resolve_target(pipeline.root, target) == target
    args = parser().parse_args(["prepare", "task01"])
    assert args.out is None


def test_prepare_reuses_builds_and_regenerates_selection(pipeline):
    first = run_pipeline(pipeline)
    pipeline.calls.clear()
    assert run_pipeline(pipeline) == first
    assert not any(a in pipeline.calls for a in (["build-simulator"], ["build-agent"]))
    assert not any("--wheel" in call for call in pipeline.calls)
    second = run_pipeline(pipeline, identifiers=["robocasa/load-condiments-in-fridge"])
    assert second["taskset"] == first["taskset"]
    assert ["generate"] in pipeline.calls
    assert second["deployment"] == first["deployment"]
    assert second["agent_image"] == first["agent_image"]
    assert Path(first["taskset"]).is_dir()


def test_runtime_update_rebuilds_owner_without_rebuilding_simulator_or_agent(pipeline):
    first = run_pipeline(pipeline)
    pipeline.calls.clear()
    runtime = pipeline.root / "third_party/RoboEnv/runtime/pyproject.toml"
    runtime.write_text("# updated runtime\n")
    second = run_pipeline(pipeline)
    assert second["runtime_wheel"] != first["runtime_wheel"]
    assert ["build-task"] in pipeline.calls
    assert ["build-simulator"] not in pipeline.calls
    assert ["build-agent"] not in pipeline.calls


def test_failed_prepare_is_not_ready_and_retry_reuses_completed_stages(pipeline):
    generate = pipeline.family.generate

    def fail(*args, **kwargs):
        raise RuntimeError("generation failed")

    pipeline.family.generate = fail
    with pytest.raises(RuntimeError, match="generation failed"):
        run_pipeline(pipeline)
    assert not (pipeline.out / "prepared.json").exists()
    pipeline.family.generate = generate
    pipeline.calls.clear()
    assert run_pipeline(pipeline)["ready"]
    assert pipeline.calls.count(["generate"]) == 1
    assert ["build-agent"] not in pipeline.calls


def test_missing_cached_agent_image_is_rebuilt(pipeline, monkeypatch):
    run_pipeline(pipeline)
    pipeline.calls.clear()
    checks = iter([True, True, False, True])  # base present, task reuse, agent missing, replacement ready
    monkeypatch.setattr(preparation, "image_available", lambda _: next(checks))
    run_pipeline(pipeline)
    assert ["build-agent"] in pipeline.calls


def test_missing_task_artifacts_are_regenerated(pipeline):
    value = run_pipeline(pipeline)
    (Path(value["taskset"]) / "01-fixture/instruction.md").unlink()
    pipeline.calls.clear()
    updated = run_pipeline(pipeline)
    assert (Path(updated["taskset"]) / "01-fixture/instruction.md").is_file()
    assert updated["taskset"] == value["taskset"]
    assert ["generate"] in pipeline.calls
    assert ["build-agent"] not in pipeline.calls


def test_generator_changes_do_not_rebuild_shared_agent_image(pipeline):
    run_pipeline(pipeline)
    (pipeline.root / "tasks/task01/build.py").write_text("# updated generator")
    pipeline.calls.clear()
    run_pipeline(pipeline)
    assert ["generate"] in pipeline.calls
    assert ["build-agent"] not in pipeline.calls
    assert ["build-simulator"] not in pipeline.calls


def test_benchmark_changes_do_not_rebuild_the_native_simulator(pipeline):
    run_pipeline(pipeline)
    (pipeline.root / "pyproject.toml").write_text("# changed benchmark\n")
    pipeline.calls.clear()
    run_pipeline(pipeline)
    builds = [call for call in pipeline.calls if "--wheel" in call]
    assert len(builds) == 1 and Path(builds[0][-1]).name == pipeline.root.name
    assert ["build-simulator"] not in pipeline.calls
    assert ["build-agent"] in pipeline.calls


@pytest.mark.parametrize("version", ["26.4.0", "v26.4.0", "lts/*", "26", "26.4.0;echo bad"])
def test_node_build_requires_an_exact_version(tmp_path, version):
    from rlebench2.agent_adapters.image import node_version

    (tmp_path / ".nvmrc").write_text(version + "\n")
    if version in {"26.4.0", "v26.4.0"}:
        assert node_version(tmp_path) == "26.4.0"
    else:
        with pytest.raises(ValueError, match="exact Node version"):
            node_version(tmp_path)


def test_existing_companions_are_reused_even_if_original_is_missing(pipeline):
    value = run_pipeline(pipeline)
    import shutil

    shutil.rmtree(pipeline.project)
    shutil.rmtree(pipeline.kinex)
    pipeline.calls.clear()
    assert run_pipeline(pipeline) == value
    assert ["build-simulator"] not in pipeline.calls


def test_staged_roboenv_edit_rebuilds_simulator_only_when_explicit(pipeline):
    run_pipeline(pipeline)
    (pipeline.root / "third_party/RoboEnv/upstreams.lock.json").write_text('{"changed": true}')
    pipeline.calls.clear()
    run_pipeline(pipeline)
    assert ["build-simulator"] not in pipeline.calls
    preparation.prepare_simulator(pipeline.root, pipeline.family, pipeline.project)
    assert ["build-simulator"] in pipeline.calls


def test_prepare_after_clean_reuses_companions_and_recreates_outputs(pipeline, monkeypatch):
    from rlebench2 import artifacts

    first = run_pipeline(pipeline)
    persistent = pipeline.root / "third_party/RoboEnv/upstreams.lock.json"
    before = (persistent.read_bytes(), persistent.stat().st_mtime_ns)
    monkeypatch.setattr(artifacts, "docker", lambda *args: "")
    artifacts.clean(pipeline.root, "task01")
    assert not pipeline.out.exists()
    assert (persistent.read_bytes(), persistent.stat().st_mtime_ns) == before
    pipeline.calls.clear()
    second = run_pipeline(pipeline)
    assert second["ready"] and second["taskset"] == first["taskset"]
    assert ["build-simulator"] not in pipeline.calls
    assert preparation.simulator_receipt(pipeline.root, pipeline.family).is_file()


def test_companion_snapshot_excludes_native_sources_and_secrets(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "pyproject.toml").write_text("local edit")
    (source / ".env").write_text("secret")
    (source / "third_party/robocasa").mkdir(parents=True)
    (source / "third_party/robocasa/asset").write_text("large native asset")
    monkeypatch.setattr(vendor, "revision", lambda _: "revision")
    staged = vendor.stage_source(source, tmp_path / "third_party/RoboEnv",
                                vendor.ROBOENV_INPUTS, ("pyproject.toml",))
    assert (staged / "pyproject.toml").read_text() == "local edit"
    assert not (staged / ".env").exists()
    assert not (staged / "third_party/robocasa").exists()
    (source / "pyproject.toml").write_text("later change")
    assert vendor.stage_source(source, staged, vendor.ROBOENV_INPUTS,
                               ("pyproject.toml",)) == staged
    assert (staged / "pyproject.toml").read_text() == "local edit"


def test_populated_companion_symlinks_skip_staging_and_track_local_edits(pipeline, monkeypatch):
    third_party = pipeline.root / "third_party"
    third_party.mkdir()
    (third_party / "RoboEnv").symlink_to(pipeline.project, target_is_directory=True)
    (third_party / "kinex").symlink_to(pipeline.kinex, target_is_directory=True)

    def forbidden(*args, **kwargs):
        raise AssertionError("Populated companion links must not stage copies")

    monkeypatch.setattr(vendor, "copy_inputs", forbidden)
    value = run_pipeline(pipeline)
    # Existing populated destinations win even if the proposed source is unavailable.
    assert vendor.companions(pipeline.root, pipeline.root / "missing-roboenv",
                             pipeline.root / "missing-kinex") == (
                                 third_party / "RoboEnv", third_party / "kinex")
    assert (third_party / "RoboEnv").is_symlink()
    assert (third_party / "kinex").is_symlink()
    assert not (pipeline.project / ".rlebench-source.json").exists()
    pipeline.calls.clear()
    assert run_pipeline(pipeline) == value
    assert ["build-simulator"] not in pipeline.calls
    (pipeline.project / "upstreams.lock.json").write_text('{"changed": true}')
    pipeline.calls.clear()
    run_pipeline(pipeline)
    assert ["build-simulator"] not in pipeline.calls
    preparation.prepare_simulator(pipeline.root, pipeline.family, pipeline.project)
    assert ["build-simulator"] in pipeline.calls


@pytest.mark.parametrize("backend", ["robocasa", "simple", "isaaclab"])
def test_simulator_build_exports_from_image_and_cleans_up(tmp_path, monkeypatch, family, backend):
    from importlib import import_module

    simulator = import_module("rlebench2.task_harness.images")
    monkeypatch.setenv("OMNI_KIT_ACCEPT_EULA", "YES")
    project = tmp_path / "RoboEnv"
    project.mkdir()
    (project / "upstreams.lock.json").write_text("{}")
    uv = tmp_path / "uv"
    uv.write_bytes(b"fixture")
    output = tmp_path / "output"
    output.mkdir()
    image = "sha256:" + "a" * 64
    calls = []

    def command(argv):
        argv = list(map(str, argv))
        calls.append(argv)
        if argv[1] == "build":
            Path(argv[argv.index("--iidfile") + 1]).write_text(image)
        if argv[1] == "cp":
            export = Path(argv[-1])
            write_json(export / "source/inventory.json", {"source_revisions": {backend: "pin"}})
            key = "downloaded_assets_verified" if backend == "robocasa" else "selected_assets_verified"
            write_json(export / "preparation.json", {key: True})
            (export / "source/tasks").mkdir()
            (export / "catalog").mkdir()

    def create(argv, **kwargs):
        assert argv == ["docker", "create", image]
        return "container\n"

    assets, receipts = tmp_path / "assets", tmp_path / "receipts"
    assets.mkdir()
    receipts.mkdir()
    if backend == "isaaclab":
        from roboenv.provisioning import booster_t2_assets

        monkeypatch.setattr(booster_t2_assets, "asset_root", lambda _: assets)

        def verify_t2(directory):
            assert directory == assets
            return {"files": 89}

        monkeypatch.setattr(booster_t2_assets, "verify_assets", verify_t2)
    write_json(receipts / "fixtures.json", {"files": []})
    (receipts / "fixtures.private.log").write_text("private")
    monkeypatch.setattr(simulator, "prepare_assets", lambda _: (assets, receipts))
    monkeypatch.setattr(simulator, "command", command)
    monkeypatch.setattr(simulator.subprocess, "check_output", create)
    value = simulator.prepare_simulator(output, backend=backend, project=project, uv=uv, tag="fixture")
    build = next(call for call in calls if call[1] == "build")
    if backend == "robocasa":
        assert build[build.index("--build-context") + 1] == f"robocasa-assets={assets}"
        assert (output / "context/asset-receipts/fixtures.json").is_file()
    else:
        assert "SIM_BASE=nvidia/cuda:12.8.1-devel-ubuntu24.04" in build
        assert "OMNI_KIT_ACCEPT_EULA=YES" in build
        assert "zstd" in (output / "context/Dockerfile").read_text()
        if backend == "isaaclab":
            assert build[build.index("--build-context") + 1] == f"t2-assets={assets}"
            dockerfile = (output / "context/Dockerfile").read_text()
            assert "COPY --from=t2-assets /checkpoints/" in dockerfile
            assert "COPY --from=t2-assets /scenes/hssd/" in dockerfile
            assert "COPY --from=t2-assets /scenes/graspnet/" in dockerfile
            assert "COPY --from=t2-assets /scenes/articulated/" not in dockerfile
    assert not (output / "context/asset-receipts/fixtures.private.log").exists()
    assert not (output / "context/RoboEnv/third_party/robocasa").exists()
    spec = read_json(value["deployment"])
    assert spec["image"] == image and spec["mounts"] == []
    assert spec["legacy_tree_required"] is False
    assert spec["source_revisions"] == {backend: "pin"}
    assert calls[-1] == ["docker", "rm", "container"]

    def fail(argv):
        if argv[1] == "cp":
            raise RuntimeError("export failed")
        command(argv)

    monkeypatch.setattr(simulator, "command", fail)
    other = tmp_path / "failed"
    other.mkdir()
    with pytest.raises(RuntimeError, match="export failed"):
        simulator.prepare_simulator(other, backend=backend, project=project, uv=uv, tag="fixture")
    assert calls[-1] == ["docker", "rm", "container"]
    assert not (other / "deployment.json").exists()


@pytest.mark.parametrize("verified", [False, True])
def test_image_metadata_exports_only_public_robocasa_catalog(
    tmp_path, family, roboenv_project, monkeypatch, verified,
):
    import runpy
    import shutil

    script = Path(__file__).resolve().parents[1] / "src/rlebench2/task_harness/templates/simulator/export.py"
    export_metadata = runpy.run_path(str(script))["export_metadata"]
    project = tmp_path / "source"
    shutil.copytree(roboenv_project / "catalog/robots/robocasa",
                    project / "catalog/robots/robocasa")
    for name in ("bindings", "deployments", "tasks", "robots/libero"):
        directory = project / "catalog" / name
        directory.mkdir(parents=True)
        (directory / "excluded.yaml").write_text("internal or unrelated")
    preparation = tmp_path / "preparation.json"
    write_json(preparation, {"downloaded_assets_verified": verified})

    def discover(root, destination, *, backends):
        assert root == project and backends == ("robocasa",)
        shutil.copytree(family.task_source(), destination / "tasks")

    monkeypatch.setitem(export_metadata.__globals__, "discover", discover)
    output = tmp_path / "export"
    if not verified:
        with pytest.raises(RuntimeError, match="asset preparation"):
            export_metadata(project, output, preparation, backend="robocasa")
        assert not output.exists()
        return
    export_metadata(project, output, preparation, backend="robocasa")
    assert {p.name for p in (output / "catalog").iterdir()} == {"robots"}
    assert {p.name for p in (output / "catalog/robots").iterdir()} == {"robocasa"}
    expected_tasks = {p.relative_to(family.task_source()) for p in family.task_source().rglob("task.yaml")}
    assert {p.relative_to(output / "source/tasks")
            for p in (output / "source/tasks").rglob("task.yaml")} == expected_tasks
    assert not list((output / "catalog").rglob("bindings.yaml"))
    assert read_json(output / "preparation.json")["downloaded_assets_verified"] is True


@pytest.mark.parametrize("relative", ["package-lock.json", "packages/core/package.json",
                                    "packages/core/assets/fixture.py", "packages/setup/package.json", "VERSION", "script/build.mjs",
                                    "src/integration/owner.ts"])
def test_kinex_edits_rebuild_only_shared_agent_image(pipeline, relative):
    run_pipeline(pipeline)
    source = pipeline.root / "third_party/kinex" / relative
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("updated build input")
    pipeline.calls.clear()
    run_pipeline(pipeline)
    assert ["build-agent"] in pipeline.calls
    assert ["build-simulator"] not in pipeline.calls
    assert not any("--wheel" in call for call in pipeline.calls)


def test_kinex_image_staging_follows_companion_link_without_copying_user_state(tmp_path):
    from rlebench2.agent_adapters.image import stage_kinex

    source = tmp_path / "checkout"
    source.mkdir()
    for name in vendor.KINEX_INPUTS:
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix or name in {".nvmrc", "VERSION", "LICENSE"}:
            path.write_text("fixture")
        else:
            path.mkdir()
            (path / "fixture.py").write_text("local edit")
    (source / ".nvmrc").write_text("26.4.0\n")
    write_json(source / "package.json", {"name": "kinex", "version": "0.4.0"})
    write_json(source / ".rlebench-source.json", {"revision": "fixture"})
    (source / ".env").write_text("private")
    (source / "node_modules").mkdir()
    (source / "node_modules/private").write_text("host dependency")
    (source / "packages/core/__pycache__").mkdir()
    (source / "packages/core/__pycache__/cached.pyc").write_bytes(b"cache")
    for name in ("dist", "node_modules"):
        (source / "packages/core" / name).mkdir()
        (source / "packages/core" / name / "generated.js").write_text("stale output")
    link = tmp_path / "third_party/kinex"
    link.parent.mkdir()
    link.symlink_to(source, target_is_directory=True)
    binary = tmp_path / "binary"
    binary.write_bytes(b"fixture")
    binary.chmod(0o755)
    out = tmp_path / "context"
    stage_kinex(link, out, uv=binary)
    assert (out / "kinex/packages/core/fixture.py").read_text() == "local edit"
    assert not (out / "kinex/.env").exists()
    assert not (out / "kinex/node_modules").exists()
    assert not (out / "kinex/packages/core/__pycache__").exists()
    assert not (out / "kinex/packages/core/dist").exists()
    assert not (out / "kinex/packages/core/node_modules").exists()
    assert (out / "bin/uv").stat().st_mode & 0o111
    before = read_json(out / "kinex/installation.json")["identity"]
    for name in vendor.KINEX_METADATA:
        assert (out / "kinex" / name).read_text() == "fixture"
    (source / "LICENSE").write_text("updated license")
    stage_kinex(link, tmp_path / "metadata", uv=binary)
    assert read_json(tmp_path / "metadata/kinex/installation.json")["identity"] != before
    for name in vendor.KINEX_METADATA:
        (source / name).unlink()
    stage_kinex(link, tmp_path / "historical", uv=binary)
    assert not (tmp_path / "historical/kinex/LICENSE").exists()
    (source / "packages/core/fixture.py").write_text("updated local edit")
    stage_kinex(link, tmp_path / "updated", uv=binary)
    assert read_json(tmp_path / "updated/kinex/installation.json")["identity"] != before
    (source / "package-lock.json").unlink()
    with pytest.raises(ValueError, match="Missing Kinex source input"):
        stage_kinex(link, tmp_path / "invalid", uv=binary)
    assert not (tmp_path / "invalid").exists()


def test_wheel_build_excludes_deleted_modules_from_old_build_tree(tmp_path, monkeypatch):
    project = tmp_path / "project"
    (project / "src/example").mkdir(parents=True)
    (project / "src/example/__init__.py").write_text("current")
    (project / "pyproject.toml").write_text("fixture")
    (project / "build/lib/example").mkdir(parents=True)
    (project / "build/lib/example/removed.py").write_text("stale")
    out = tmp_path / "wheels"
    calls = []

    def build(argv):
        snapshot = Path(argv[-1])
        assert snapshot != project
        assert (snapshot / "src/example/__init__.py").read_text() == "current"
        assert not (snapshot / "build").exists()
        assert not list(snapshot.rglob("removed.py"))
        calls.append(snapshot)
        (out / "example.whl").write_bytes(b"wheel")

    monkeypatch.setattr(preparation, "command", build)
    preparation.build_wheel(project, out)
    assert (out / "example.whl").is_file()
    assert len(calls) == 1 and not calls[0].exists()


def test_distributions_include_tasks_and_runtime_without_local_tools(tmp_path):
    root = Path(__file__).resolve().parents[1]
    source = tmp_path / "source"
    names = ["pyproject.toml", "MANIFEST.in", "Makefile", "README.md", "src", "docs", "tests",
             "tasks/task11/stepped.yaml"]
    for pattern in ("tasks/task*/README.md", "tasks/task*/__init__.py", "tasks/task*/build.py",
                    "tasks/task*/manifest.yaml", "tasks/task*/catalog/*/task.yaml"):
        names.extend(str(path.relative_to(root)) for path in root.glob(pattern))
    vendor.copy_inputs(root, source, names)
    local_files = (".env", ".local/run.json", ".agents/SKILL.md", "jobs/result.json",
                   "third_party/kinex/package.json", "tasks/task01/dev/test_local.py",
                   "tasks/task01/experiments.py", "tasks/task01/experiments/run.yaml",
                   "src/rlebench2/task_harness/templates/__pycache__/stale.pyc")
    for name in local_files:
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("local-only fixture")
    output = tmp_path / "dist"
    result = subprocess.run([sys.executable, "-m", "build", "--no-isolation",
                             "--outdir", str(output), str(source)],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    with tarfile.open(next(output.glob("*.tar.gz"))) as archive:
        members = {str(Path(member.name).relative_to(Path(member.name).parts[0]))
                   for member in archive.getmembers() if member.isfile()}
    required = {str(path.relative_to(root)) for pattern in (
        "tasks/task*/catalog/*/task.yaml", "tasks/task*/manifest.yaml", "tasks/task*/build.py",
        "tasks/task*/__init__.py", "tasks/task*/README.md", "docs/*.md", "tests/*.py")
        for path in root.glob(pattern)}
    assert required | {"Makefile", "MANIFEST.in", "README.md", "pyproject.toml",
                       "tasks/task11/stepped.yaml"} <= members
    assert not set(local_files) & members
    with zipfile.ZipFile(next(output.glob("*.whl"))) as wheel:
        installed = set(wheel.namelist())
    runtime = {str(path.relative_to(root / "src")) for path in (root / "src/rlebench2").rglob("*")
               if path.is_file() and "__pycache__" not in path.parts}
    assert runtime <= installed
    assert not any(name.startswith(("tasks/", "tests/", "docs/", "jobs/", "third_party/"))
                   or "__pycache__" in name for name in installed)


def test_protocol_source_changes_regenerate_tasks_without_rebuilding_images(pipeline):
    run_pipeline(pipeline)
    (pipeline.root / "tasks/task01/manifest.yaml").write_text("# updated protocol")
    pipeline.calls.clear()
    run_pipeline(pipeline)
    assert ["generate"] in pipeline.calls
    assert ["build-agent"] not in pipeline.calls
    assert ["build-simulator"] not in pipeline.calls


def test_task_preparation_requires_base_and_never_builds_it_implicitly(pipeline):
    p = pipeline
    with pytest.raises(ValueError, match="Build the simulator first"):
        preparation.prepare(p.root, p.family, p.project, p.kinex)
    assert ["build-simulator"] not in p.calls
    assert ["build-agent"] not in p.calls
    assert not p.out.exists()


def test_missing_simulator_image_requires_explicit_rebuild(pipeline, monkeypatch):
    run_pipeline(pipeline)
    pipeline.calls.clear()
    monkeypatch.setattr(preparation, "image_available", lambda _: False)
    with pytest.raises(ValueError, match="Simulator image or exports are missing"):
        run_pipeline(pipeline)
    assert ["build-simulator"] not in pipeline.calls
    assert ["build-task"] not in pipeline.calls


def test_shared_owner_changes_rebuild_both_consuming_images_but_not_simulator(pipeline):
    run_pipeline(pipeline)
    coordinator = pipeline.root / "src/rlebench2/task_harness/coordinator.py"
    coordinator.parent.mkdir(parents=True)
    coordinator.write_text("# updated coordinator")
    pipeline.calls.clear()
    run_pipeline(pipeline)
    assert ["build-task"] in pipeline.calls
    assert ["build-agent"] in pipeline.calls
    assert ["build-simulator"] not in pipeline.calls


def test_simulator_cleanup_preserves_task_outputs(pipeline, monkeypatch):
    from rlebench2 import artifacts

    value = run_pipeline(pipeline)
    monkeypatch.setattr(artifacts, "docker", lambda *args: "")
    artifacts.clean(pipeline.root, preparation.simulator_owner(pipeline.family))
    assert not preparation.simulator_receipt(pipeline.root, pipeline.family).exists()
    assert (Path(value["taskset"]) / "01-fixture/task.toml").is_file()
    assert (pipeline.out / "prepared.json").is_file()


def test_task_image_uses_named_base_and_installs_only_small_task_inputs(tmp_path, family, monkeypatch):
    from importlib import import_module

    image = import_module("rlebench2.task_harness.images")
    deployment = tmp_path / "base.json"
    write_json(deployment, {"image": "sha256:base", "mounts": [], "backend": "robocasa"})
    sdk, bench = tmp_path / "sdk.whl", tmp_path / "bench.whl"
    sdk.write_bytes(b"sdk")
    bench.write_bytes(b"benchmark")
    monkeypatch.setattr(image.subprocess, "check_output", lambda *a, **kw: '["simulator:fixed"]')
    calls = []

    def build(argv):
        calls.append(list(map(str, argv)))
        Path(argv[argv.index("--iidfile") + 1]).write_text("sha256:task")

    monkeypatch.setattr(image, "command", build)
    output = tmp_path / "task"
    value = image.prepare_task_image(output, deployment=deployment, sdk_wheel=sdk, bench_wheel=bench)
    assert "SIM_IMAGE=simulator:fixed" in calls[0]
    assert read_json(value["deployment"])["image"] == "sha256:task"
    assert read_json(value["deployment"])["benchmark_runtime"] == "rlebench/task-harness/7"
    assert "benchmark-wheels" in (output / "Dockerfile").read_text()
    assert not (output / "harness").exists()
    assert not (output / "harness/verify.py").exists()
    assert not (output / "RoboEnv").exists()
    assert not (output / "assets").exists()
    monkeypatch.setattr(image.subprocess, "check_output", lambda *a, **kw: '[]')
    with pytest.raises(ValueError, match="local image tag"):
        image.prepare_task_image(tmp_path / "invalid", deployment=deployment,
                                 sdk_wheel=sdk, bench_wheel=bench)
    assert not (tmp_path / "invalid").exists()


def test_invalid_simulator_receipt_fails_before_task_outputs(pipeline):
    p = pipeline
    write_json(preparation.simulator_receipt(p.root, p.family), {
        "schema": "rlebench/simulator/1", "ready": True, "backend": "robocasa",
    })
    with pytest.raises(ValueError, match="Invalid simulator receipt"):
        preparation.prepare(p.root, p.family, p.project, p.kinex)
    assert not p.out.exists()
    assert ["build-simulator"] not in p.calls
    assert ["build-task"] not in p.calls


def test_preparation_records_effective_staged_kinex_version(pipeline):
    p = pipeline
    write_json(p.kinex / "package.json", {"version": "0.6.0"})
    assert run_pipeline(p)["kinex_version"] == "0.6.0"
    # A changed --kinex argument does not replace a populated companion snapshot.
    write_json(p.kinex / "package.json", {"version": "0.6.1"})
    assert run_pipeline(p)["kinex_version"] == "0.6.0"
    p.calls.clear()
    write_json(p.root / "third_party/kinex/package.json", {"version": "0.6.1"})
    value = run_pipeline(p)
    assert value["kinex_version"] == "0.6.1" and value["ready"]
    assert ["build-agent"] in p.calls


def test_shared_simulator_recipe_changes_invalidate_cached_image(pipeline):
    p = pipeline
    recipe = p.root / "src/shared-image.py"
    recipe.parent.mkdir()
    recipe.write_text("recipe = 1\n")
    p.family.simulator_inputs = ["src/shared-image.py"]
    preparation.prepare_simulator(p.root, p.family, p.project)
    preparation.prepare_simulator(p.root, p.family, p.project)
    assert p.calls.count(["build-simulator"]) == 1
    recipe.write_text("recipe = 2\n")
    preparation.prepare_simulator(p.root, p.family, p.project)
    assert p.calls.count(["build-simulator"]) == 2


@pytest.mark.parametrize("verified", [False, True])
def test_image_export_requires_verified_assets(tmp_path, monkeypatch, verified):
    import runpy

    export = runpy.run_path(str(Path(__file__).resolve().parents[1] / "src/rlebench2/task_harness/templates/simulator/export.py"))[
        "export_metadata"]
    project = tmp_path / "project"
    (project / "catalog/robots/libero/fixture").mkdir(parents=True)
    (project / "catalog/robots/libero/fixture/workspace.yaml").write_text("public facts")
    (project / "catalog/tasks").mkdir()
    (project / "catalog/tasks/private.txt").write_text("must not be copied")
    preparation = tmp_path / "preparation.json"
    write_json(preparation, {"installed": True})
    if verified:
        import hashlib

        files = {}
        for index in range(260):
            path = project / "assets" / str(index)
            path.parent.mkdir(exist_ok=True)
            path.write_text(str(index))
            files[str(path.relative_to(project))] = hashlib.sha256(path.read_bytes()).hexdigest()
        write_json(project / ".cache/roboenv/libero-assets.json", {
            "schema": "roboenv/libero-assets/1", "tasks": 130, "files": files})

    def discover(root, out, *, backends):
        assert root == project and backends == ("libero",)
        (out / "tasks").mkdir(parents=True)
        write_json(out / "inventory.json", {"source_revisions": {"LIBERO": "fixture"}})

    monkeypatch.setitem(export.__globals__, "discover", discover)
    output = tmp_path / "export"
    if not verified:
        with pytest.raises(RuntimeError, match="asset preparation"):
            export(project, output, preparation, backend="libero")
        assert not output.exists()
    else:
        export(project, output, preparation, backend="libero")
        assert (output / "catalog/robots/libero/fixture/workspace.yaml").is_file()
        assert not (output / "catalog/tasks").exists()
        assert read_json(output / "preparation.json")["environment_assets_verified"]


@pytest.mark.parametrize("verified", [True, False])
def test_simple_asset_preparation_uses_current_roboenv(tmp_path, monkeypatch, verified):
    import runpy

    templates = Path(__file__).resolve().parents[1] / "src/rlebench2/task_harness/templates/simulator"
    monkeypatch.syspath_prepend(str(templates))
    prepare = runpy.run_path(str(templates / "install.py"))["prepare_selected"]
    monkeypatch.setitem(prepare.__globals__, "prepare", lambda *args, **kwargs: {
        "installed": True, "environment_assets_verified": verified})
    if not verified:
        with pytest.raises(RuntimeError):
            prepare("simple", tmp_path, tmp_path / "prefix")
        return
    result = prepare("simple", tmp_path, tmp_path / "prefix")
    assert result["selected_assets_verified"] is True
