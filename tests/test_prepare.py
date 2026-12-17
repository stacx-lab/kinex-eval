import hashlib
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from kinex_eval import prepare as preparation
from kinex_eval import vendor
from kinex_eval.cli import parser
from kinex_eval.io import read_json, write_json
from kinex_eval.task_harness import RUNTIME_SCHEMA, sim_images


def test_companion_snapshot_materializes_internal_device_directories(tmp_path):
    source = tmp_path / "source"
    devices = source / "simulators/example/devices"
    shared = source / "simulators/shared/world"
    shared.mkdir(parents=True)
    devices.mkdir(parents=True)
    (shared / "profile.yaml").write_text("operations: {wait: {endpoint: /world/wait}}")
    (devices / "world").symlink_to(shared, target_is_directory=True)
    target = tmp_path / "snapshot"
    vendor.copy_inputs(source, target, vendor.KINEX_SIM_INPUTS, dereference=True)
    exported = target / "simulators/example/devices/world"
    assert not exported.is_symlink()
    assert (exported / "profile.yaml").read_bytes() == (shared / "profile.yaml").read_bytes()
    (shared / "cycle").symlink_to(devices, target_is_directory=True)
    with pytest.raises(ValueError, match="directory cycle"):
        vendor.copy_inputs(source, tmp_path / "cycle", vendor.KINEX_SIM_INPUTS, dereference=True)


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
    baseline = vendor.freeze_kinex(source, tmp_path / "baseline", ref="HEAD")
    improved = vendor.freeze_kinex(source, tmp_path / "improved")
    assert (baseline / "src/runtime.ts").read_text() == "baseline"
    assert not (baseline / "src/local.ts").exists()
    assert (improved / "src/runtime.ts").read_text() == "improved"
    assert (improved / "src/local.ts").read_text() == "untracked improvement"
    assert tracked.read_text() == "improved"
    commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    assert read_json(baseline / ".kinex-eval-source.json") == {"revision": commit, "ref": "HEAD", "mode": "git"}
    assert read_json(improved / ".kinex-eval-source.json") == {"revision": commit, "ref": None, "mode": "workspace"}
    tracked.write_text("latest")
    assert vendor.freeze_kinex(source, tmp_path / "improved") == improved
    assert (improved / "src/runtime.ts").read_text() == "latest"


def test_prepared_variants_keep_separate_tasksets_and_cleanup(pipeline):
    from kinex_eval.artifacts import clean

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
    root, project, kinex = (tmp_path / name for name in ("bench", "kinex-sim", "kinex"))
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
    (project / "pixi.lock").write_text("fixture")
    (project / "VERSION").write_text("1.1.2")
    (project / "src/kinex_sim").mkdir(parents=True)
    (project / "src/kinex_sim/__init__.py").touch()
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
            name = "kinex_eval"
            destination = Path(argv[argv.index("--outdir") + 1])
            config = source / "pyproject.toml"
            (destination / f"{name}-0.1.0-py3-none-any.whl").write_text(
                name + (config.read_text() if config.exists() else ""))

    def simulator(directory, **kwargs):
        calls.append(["build-simulator"])
        assert kwargs["project"] == root / "third_party/kinex-sim"
        write_json(directory / "deployment.json", {"image": "sha256:sim"})
        tasks = [{"id": task["id"], "native_task": "Fixture", "max_steps": 600}
                 for task, _ in catalog(family.task_source(), family.configuration())]
        write_json(directory / "source/tasks.json", tasks)
        return {"deployment": str(directory / "deployment.json"),
                "source": str(directory / "source")}

    def task_image(directory, **kwargs):
        calls.append(["build-task"])
        assert read_json(kwargs["deployment"])["image"] == "sha256:sim"
        assert "sdk_wheel" not in kwargs and Path(kwargs["bench_wheel"]).name.startswith("kinex_eval-")
        write_json(directory / "deployment.json", {"image": "sha256:task"})
        return {"deployment": str(directory / "deployment.json")}

    def agent(directory, **kwargs):
        calls.append(["build-agent"])
        assert (kwargs["kinex"] / "package.json").is_file()
        return {"agent_image": "sha256:agent"}

    def generate(config, source, inventory, deployment, destination, **kwargs):
        calls.append(["generate"])
        assert kwargs["agent_image"] == "sha256:agent"
        assert (Path(inventory) / "tasks.json").is_file()
        task = destination / "01-fixture"
        (task / "environment").mkdir(parents=True)
        (task / "tests").mkdir()
        (task / "task.toml").write_text('schema_version = "1.4"\n')
        (task / "instruction.md").write_text("fixture")
        (task / "tests/test.sh").write_text("#!/bin/sh\n")

    from kinex_eval.task_harness.catalog import catalog

    monkeypatch.setattr(preparation, "command", command)
    monkeypatch.setattr(preparation, "prepare_agent", agent)
    monkeypatch.setattr(sim_images, "prepare_simulator", simulator)
    module = SimpleNamespace(__file__=str(task / "build.py"), configuration=family.configuration,
                             task_source=family.task_source, prepare_task_image=task_image,
                             generate=generate)
    return SimpleNamespace(root=root, project=project, kinex=kinex, family=module,
                           calls=calls, out=root / ".local/prepared/task01")


def run_pipeline(pipeline, **kwargs):
    p = pipeline
    if not preparation.simulator_receipt(p.root, p.family).exists():
        preparation.prepare_simulator(p.root, p.family, p.project)
    return preparation.prepare(p.root, p.family, p.project, p.kinex, **kwargs)


def test_prepare_finishes_every_stage_and_family_runs_without_extra_paths(pipeline):
    value = run_pipeline(pipeline)
    assert value["ready"] is True and value["provider"] == "kinex-sim"
    for name in ("deployment", "bench_wheel"):
        assert Path(value[name]).is_relative_to(pipeline.out)
    assert "catalog" not in value
    assert Path(value["source"]).is_relative_to(pipeline.root / ".local/simulators/kinex-sim-robocasa")
    assert Path(value["taskset"]) == pipeline.root / "generated/task01"
    assert not (pipeline.project / ".cache").exists()
    assert ["build-agent"] in pipeline.calls
    target = preparation.resolve_target(pipeline.root, "task01")
    assert target == Path(value["taskset"])
    assert preparation.resolve_target(pipeline.root, pipeline.out) == target
    assert preparation.resolve_target(pipeline.root, "task01/01-fixture") == target / "01-fixture"
    assert preparation.resolve_target(pipeline.root, target) == target
    args = parser().parse_args(["prepare", "task01"])
    assert args.out is None and args.kinex_sim == Path("../kinex-sim")


def test_prepare_builds_from_the_current_sources_every_time_but_never_the_simulator(pipeline):
    first = run_pipeline(pipeline)
    pipeline.calls.clear()
    second = run_pipeline(pipeline, identifiers=["robocasa/close-blender-lid"])
    assert second["taskset"] == first["taskset"]
    assert sum("--wheel" in call for call in pipeline.calls) == 1
    for stage in (["build-task"], ["build-agent"], ["generate"]):
        assert stage in pipeline.calls
    assert ["build-simulator"] not in pipeline.calls
    artifacts = pipeline.out / "builds/artifacts"
    assert sorted(path.name.rsplit("-", 1)[0] for path in artifacts.iterdir()) == [
        "agent-image", "benchmark-wheel", "task-image"]
    assert Path(second["bench_wheel"]).is_file() and not Path(first["bench_wheel"]).exists()


def test_prepare_rejects_tasks_missing_from_the_prepared_inventory(pipeline):
    run_pipeline(pipeline)
    source = Path(read_json(preparation.simulator_receipt(pipeline.root, pipeline.family))["source"])
    write_json(source / "tasks.json", read_json(source / "tasks.json")[1:])
    with pytest.raises(ValueError, match="does not provide the curated task"):
        run_pipeline(pipeline)


def test_kinex_sim_edits_require_an_explicit_simulator_rebuild(pipeline):
    run_pipeline(pipeline)
    (pipeline.project / "pyproject.toml").write_text("# updated kinex-sim\n")
    pipeline.calls.clear()
    value = run_pipeline(pipeline)
    assert "sdk_wheel" not in value
    assert ["build-simulator"] not in pipeline.calls
    preparation.prepare_simulator(pipeline.root, pipeline.family, pipeline.project)
    assert ["build-simulator"] in pipeline.calls


def test_failed_prepare_is_not_ready(pipeline):
    generate = pipeline.family.generate

    def fail(*args, **kwargs):
        raise RuntimeError("generation failed")

    pipeline.family.generate = fail
    with pytest.raises(RuntimeError, match="generation failed"):
        run_pipeline(pipeline)
    assert not (pipeline.out / "prepared.json").exists()
    pipeline.family.generate = generate
    assert run_pipeline(pipeline)["ready"]


def test_missing_task_artifacts_are_regenerated(pipeline):
    value = run_pipeline(pipeline)
    (Path(value["taskset"]) / "01-fixture/instruction.md").unlink()
    pipeline.calls.clear()
    updated = run_pipeline(pipeline)
    assert (Path(updated["taskset"]) / "01-fixture/instruction.md").is_file()
    assert updated["taskset"] == value["taskset"]
    assert ["generate"] in pipeline.calls


@pytest.mark.parametrize("version", ["26.4.0", "v26.4.0", "lts/*", "26", "26.4.0;echo bad"])
def test_node_build_requires_an_exact_version(tmp_path, version):
    from kinex_eval.agent_adapters.image import node_version

    (tmp_path / ".nvmrc").write_text(version + "\n")
    if version in {"26.4.0", "v26.4.0"}:
        assert node_version(tmp_path) == "26.4.0"
    else:
        with pytest.raises(ValueError, match="exact Node version"):
            node_version(tmp_path)


def test_kinex_sim_link_follows_the_given_checkout(pipeline, tmp_path):
    import shutil

    run_pipeline(pipeline)
    link = pipeline.root / "third_party/kinex-sim"
    assert link.is_symlink() and link.resolve() == pipeline.project
    moved = shutil.copytree(pipeline.project, tmp_path / "other-kinex-sim")
    assert vendor.link_source(moved, link, preparation.KINEX_SIM_REQUIRED) == link
    assert link.resolve() == moved
    shutil.rmtree(moved)
    with pytest.raises(ValueError, match="Missing companion sources"):
        vendor.link_source(moved, link, preparation.KINEX_SIM_REQUIRED)


def test_kinex_sim_snapshot_from_an_earlier_kinex_eval_is_refused(pipeline):
    snapshot = pipeline.root / "third_party/kinex-sim"
    snapshot.mkdir(parents=True)
    (snapshot / "pixi.lock").write_text("stale")
    with pytest.raises(ValueError, match="remove it"):
        run_pipeline(pipeline)
    assert (snapshot / "pixi.lock").read_text() == "stale"


def test_prepare_after_clean_keeps_the_kinex_sim_link_and_recreates_outputs(pipeline, monkeypatch):
    from kinex_eval import artifacts

    first = run_pipeline(pipeline)
    persistent = pipeline.root / "third_party/kinex-sim/pixi.lock"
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


def test_kinex_sim_build_context_excludes_native_sources_and_secrets(tmp_path):
    source = tmp_path / "source"
    (source / "src/kinex_sim").mkdir(parents=True)
    (source / "pyproject.toml").write_text("local edit")
    (source / ".env").write_text("secret")
    (source / ".runtime/assets/libero").mkdir(parents=True)
    (source / ".runtime/assets/libero/asset").write_text("large native asset")
    (source / "third_party/libero").mkdir(parents=True)
    (source / "third_party/libero/source.py").write_text("pinned native source")
    link = tmp_path / "third_party/kinex-sim"
    link.parent.mkdir()
    link.symlink_to(source, target_is_directory=True)
    vendor.copy_inputs(link, tmp_path / "context", vendor.KINEX_SIM_INPUTS, dereference=True)
    assert (tmp_path / "context/pyproject.toml").read_text() == "local edit"
    assert not any((tmp_path / "context" / name).exists() for name in (".env", ".runtime", "third_party"))


def test_kinex_sim_link_tracks_local_edits(pipeline):
    third_party = pipeline.root / "third_party"
    third_party.mkdir()
    (third_party / "kinex-sim").symlink_to(pipeline.project, target_is_directory=True)
    run_pipeline(pipeline)
    assert (third_party / "kinex-sim").is_symlink()
    assert not (pipeline.project / ".kinex-eval-source.json").exists()
    (pipeline.project / "pixi.lock").write_text("changed")
    assert run_pipeline(pipeline)["ready"]
    assert (third_party / "kinex-sim/pixi.lock").read_text() == "changed"


@pytest.mark.parametrize("backend", ["libero", "robodojo", "behavior", "handson"])
def test_kinex_sim_simulator_image_uses_backend_base_and_operator_assets(tmp_path, monkeypatch, backend):
    project, assets = tmp_path / "kinex-sim", tmp_path / "assets"
    (project / "src/kinex_sim").mkdir(parents=True)
    (project / "pixi.toml").touch()
    simulator = project / "simulators" / backend
    simulator.mkdir(parents=True)
    (simulator / "simulator.toml").write_text(
        f'name = "{backend}"\ntask_catalog = "inventory.toml"\nsource_revision = "upstream"\n[configurations.private]\n')
    (simulator / "inventory.toml").write_text(
        f'[[tasks]]\nid = "{backend}/fixture"\nrobot = "{backend}/robot"\nnative_task = "fixture"\nmax_steps = 42\n')
    (project / "pixi.lock").write_text("lock")
    if backend == "libero":
        assets = project / ".runtime/assets"
    if backend != "handson":
        (assets / backend).mkdir(parents=True)
        (assets / backend / "large-asset").write_bytes(b"external")
    if backend == "robodojo":
        monkeypatch.setattr("kinex_sim.catalog.instances", lambda name, source: {
            f"{name}/fixture": [{"layout_id": 0, "layout_file": "fixture_0.json",
                                 "layout_sha256": hashlib.sha256(b"{}").hexdigest()}]})
    uv = tmp_path / "uv"
    uv.write_text("fixture")
    if backend == "libero":
        monkeypatch.delenv("KINEX_SIM_ASSET_ROOT", raising=False)
    else:
        monkeypatch.setenv("KINEX_SIM_ASSET_ROOT", str(assets))
    monkeypatch.setattr(sim_images.shutil, "which", lambda _: str(uv))
    monkeypatch.setattr(sim_images, "require_build_space", lambda *args, **kwargs: None)
    if backend == "behavior":
        monkeypatch.delenv("KINEX_SIM_BEHAVIOR_ACCEPT_LICENSE", raising=False)
        with pytest.raises(ValueError, match="explicit existing license acceptance"):
            sim_images.prepare_simulator(tmp_path / "refused", backend=backend, project=project,
                                         uv=uv, tag="fixture")
        assert not (tmp_path / "refused").exists()
        monkeypatch.setenv("KINEX_SIM_BEHAVIOR_ACCEPT_LICENSE", "YES")
    calls = []

    def command(argv):
        argv = list(map(str, argv))
        calls.append(argv)
        if argv[1] == "build":
            Path(argv[argv.index("--iidfile") + 1]).write_text("sha256:" + "a" * 64)

    def output_of(argv, **kwargs):
        calls.append(argv)
        return {"create": "container", "commit": "sha256:" + "b" * 64}[argv[1]]

    monkeypatch.setattr(sim_images.subprocess, "check_output", output_of)
    monkeypatch.setattr(sim_images, "command", command)
    output = tmp_path / "output"
    value = sim_images.prepare_simulator(output, backend=backend, project=project, uv=uv, tag="fixture")
    recipe = (output / "context/Dockerfile").read_text()
    isaac = backend != "libero"
    assert recipe.startswith("# syntax=docker/dockerfile:1\nFROM " + (
        "nvidia/cuda:12.8.1-devel-ubuntu24.04" if isaac else "ubuntu:24.04"))
    assert ("KINEX_SIM_BEHAVIOR_ACCEPT_LICENSE=YES" in recipe) is (backend == "behavior")
    assert not list((output / "context").rglob("large-asset"))
    if backend == "handson":
        assert "--runtime-only" not in recipe and "--assets-only" not in recipe
        assert len(calls) == 1 and "--tag" in calls[0]
        deployment = read_json(value["deployment"])
        assert "asset_directory" not in deployment and deployment["image"] == "sha256:" + "a" * 64
        assert deployment["source_identities"]["manifest"]["source_revision"] == "upstream"
        return
    assert "--runtime-only" in recipe and "COPY --from=assets" not in recipe
    assert "--build-context" not in calls[0] and str(assets) not in recipe
    assert [call[1] for call in calls] == ["build", "create", "start", "commit", "rm"]
    create = calls[1]
    assert "--assets-only" in create and create[create.index("--network") + 1] == "none"
    assert f"type=bind,src={assets / backend},dst=/opt/kinex-assets/{backend},readonly" in create
    assert set(value) == {"source", "deployment"}
    assert not (output / "catalog").exists()
    expected = {"id": f"{backend}/fixture", "native_task": "fixture", "max_steps": 42}
    if backend == "robodojo":
        expected["saved_layouts"] = [{
            "layout_id": 0, "layout_file": "fixture_0.json",
            "layout_sha256": hashlib.sha256(b"{}").hexdigest(),
        }]
    assert read_json(Path(value["source"]) / "tasks.json") == [expected]
    deployment = read_json(value["deployment"])
    assert deployment["schema"] == "kinex-sim/deployment/1"
    assert deployment["asset_directory"] == str(assets / backend)
    assert deployment["image"] == "sha256:" + "b" * 64
    assert deployment["source_identities"] == (
        {"manifest": {"source_revision": "upstream"}} if backend == "robodojo" else {})


@pytest.mark.parametrize("relative", ["package-lock.json", "packages/core/package.json",
                                    "packages/core/assets/fixture.py", "packages/setup/package.json", "VERSION",
                                    "script/build.mjs", "src/integration/owner.ts"])
def test_kinex_edits_reach_the_agent_image(pipeline, relative):
    run_pipeline(pipeline)
    source = pipeline.kinex / relative
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("updated build input")
    pipeline.calls.clear()
    run_pipeline(pipeline)
    assert ["build-agent"] in pipeline.calls
    assert (pipeline.out / "sources/kinex" / relative).read_text() == "updated build input"
    assert ["build-simulator"] not in pipeline.calls


def test_kinex_image_staging_follows_companion_link_without_copying_user_state(tmp_path):
    from kinex_eval.agent_adapters.image import stage_kinex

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
    write_json(source / ".kinex-eval-source.json", {"revision": "fixture"})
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
    assert read_json(out / "kinex/installation.json") == {
        "revision": "fixture", "source": {"revision": "fixture"}, "version": "0.4.0"}
    for name in vendor.KINEX_METADATA:
        assert (out / "kinex" / name).read_text() == "fixture"
    for name in vendor.KINEX_METADATA:
        (source / name).unlink()
    stage_kinex(link, tmp_path / "without-metadata", uv=binary)
    assert not (tmp_path / "without-metadata/kinex/LICENSE").exists()
    (source / "packages/core/fixture.py").write_text("updated local edit")
    stage_kinex(link, tmp_path / "updated", uv=binary)
    assert (tmp_path / "updated/kinex/packages/core/fixture.py").read_text() == "updated local edit"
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
    names = ["pyproject.toml", "VERSION", "LICENSE", "THIRD_PARTY_NOTICES.txt", "MANIFEST.in", "Makefile",
             "README.md", "src", "docs", "tests"]
    for pattern in ("tasks/task*/README.md", "tasks/task*/__init__.py", "tasks/task*/build.py",
                    "tasks/task*/manifest.yaml", "tasks/task*/catalog/*/task.yaml"):
        names.extend(str(path.relative_to(root)) for path in root.glob(pattern))
    vendor.copy_inputs(root, source, names)
    local_files = (".env", ".local/run.json", ".agents/SKILL.md", "jobs/result.json",
                   "third_party/kinex/package.json", "tasks/task01/dev/test_local.py",
                   "tasks/task01/experiments.py", "tasks/task01/experiments/run.yaml",
                   "src/kinex_eval/task_harness/templates/__pycache__/stale.pyc")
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
    assert required | {"Makefile", "MANIFEST.in", "README.md", "pyproject.toml", "VERSION", "LICENSE",
                       "THIRD_PARTY_NOTICES.txt"} <= members
    assert not set(local_files) & members
    with zipfile.ZipFile(next(output.glob("*.whl"))) as wheel:
        installed = set(wheel.namelist())
    runtime = {str(path.relative_to(root / "src")) for path in (root / "src/kinex_eval").rglob("*")
               if path.is_file() and "__pycache__" not in path.parts}
    assert runtime <= installed
    assert not any(name.startswith(("tasks/", "tests/", "docs/", "jobs/", "third_party/"))
                   or "__pycache__" in name for name in installed)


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


def test_simulator_cleanup_preserves_task_outputs(pipeline, monkeypatch):
    from kinex_eval import artifacts

    value = run_pipeline(pipeline)
    monkeypatch.setattr(artifacts, "docker", lambda *args: "")
    artifacts.clean(pipeline.root, preparation.simulator_owner(pipeline.family))
    assert not preparation.simulator_receipt(pipeline.root, pipeline.family).exists()
    assert (Path(value["taskset"]) / "01-fixture/task.toml").is_file()
    assert (pipeline.out / "prepared.json").is_file()


def test_task_image_uses_named_base_and_installs_only_small_task_inputs(tmp_path, family, monkeypatch):
    from importlib import import_module

    image = import_module("kinex_eval.task_harness.images")
    deployment = tmp_path / "base.json"
    write_json(deployment, {"image": "sha256:base", "backend": "robocasa"})
    bench = tmp_path / "bench.whl"
    bench.write_bytes(b"benchmark")
    monkeypatch.setattr(image.subprocess, "check_output", lambda *a, **kw: '["simulator:fixed"]')
    calls = []

    def build(argv):
        calls.append(list(map(str, argv)))
        Path(argv[argv.index("--iidfile") + 1]).write_text("sha256:task")

    monkeypatch.setattr(image, "command", build)
    output = tmp_path / "task"
    value = image.prepare_task_image(output, deployment=deployment, bench_wheel=bench)
    assert "SIM_IMAGE=simulator:fixed" in calls[0]
    assert read_json(value["deployment"])["image"] == "sha256:task"
    assert read_json(value["deployment"])["benchmark_runtime"] == RUNTIME_SCHEMA
    assert "benchmark-wheels" in (output / "Dockerfile").read_text()
    assert list((output / "wheels").iterdir()) == [output / "wheels/bench.whl"]
    assert not (output / "harness").exists()
    assert not (output / "harness/verify.py").exists()
    assert not (output / "kinex-sim").exists()
    assert not (output / "assets").exists()
    monkeypatch.setattr(image.subprocess, "check_output", lambda *a, **kw: '[]')
    with pytest.raises(ValueError, match="local image tag"):
        image.prepare_task_image(tmp_path / "invalid", deployment=deployment,
                                 bench_wheel=bench)
    assert not (tmp_path / "invalid").exists()


def test_invalid_simulator_receipt_fails_before_task_outputs(pipeline):
    p = pipeline
    write_json(preparation.simulator_receipt(p.root, p.family), {
        "schema": "kinex-eval/simulator/2", "ready": True, "backend": "robocasa",
    })
    with pytest.raises(ValueError, match="Invalid simulator receipt"):
        preparation.prepare(p.root, p.family, p.project, p.kinex)
    assert not p.out.exists()
    assert ["build-simulator"] not in p.calls
    assert ["build-task"] not in p.calls


def test_preparation_records_the_frozen_kinex_version(pipeline):
    p = pipeline
    write_json(p.kinex / "package.json", {"version": "0.6.0"})
    first = run_pipeline(p)
    assert first["kinex_version"] == "0.6.0"
    p.calls.clear()
    write_json(p.kinex / "package.json", {"version": "0.6.1"})
    value = run_pipeline(p)
    assert value["kinex_version"] == "0.6.1" and value["ready"]
    assert value["kinex_source"] == {"revision": "revision", "ref": None, "mode": "workspace"}
    assert ["build-agent"] in p.calls


def test_prepare_sim_builds_every_time_and_keeps_only_the_latest_build(pipeline):
    p = pipeline
    first = preparation.prepare_simulator(p.root, p.family, p.project)
    second = preparation.prepare_simulator(p.root, p.family, p.project)
    assert p.calls.count(["build-simulator"]) == 2
    assert not Path(first["deployment"]).exists() and Path(second["deployment"]).is_file()
    assert read_json(preparation.simulator_receipt(p.root, p.family)) == second


def test_asset_link_failure_discards_container_without_committing(tmp_path, monkeypatch):
    calls = []

    def command(argv):
        calls.append(argv)
        if argv[1] == "start":
            raise subprocess.CalledProcessError(1, argv)

    monkeypatch.setattr(sim_images, "command", command)
    monkeypatch.setattr(sim_images.subprocess, "check_output", lambda argv, **kw: "temporary" if argv[1] == "create"
                        else pytest.fail("failed preparation must not publish an image"))
    with pytest.raises(subprocess.CalledProcessError):
        sim_images.link_assets("runtime", "libero", tmp_path, "example")
    assert calls[-1] == ["docker", "rm", "--force", "temporary"]


def test_missing_external_assets_stop_task_preparation(pipeline):
    run_pipeline(pipeline)
    deployment = read_json(preparation.simulator_receipt(pipeline.root, pipeline.family))["deployment"]
    write_json(deployment, {**read_json(deployment), "asset_directory": str(pipeline.root / "missing")})
    pipeline.calls.clear()
    with pytest.raises(ValueError, match="Simulator assets are missing"):
        run_pipeline(pipeline)
    assert ["build-task"] not in pipeline.calls
