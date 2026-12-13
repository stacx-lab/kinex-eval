"""Build simulator bases explicitly, then prepare task images using those bases."""

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .agent_adapters.image import prepare_agent
from .artifacts import image_labels, image_prefix, operation_lock, track_output
from .io import command, digest, read_json, revision, write_json
from .tasksets import publish
from .vendor import copy_inputs, freeze_kinex, link_source

KINEX_SIM_REQUIRED = ("pyproject.toml", "VERSION", "pixi.lock", "src/kinex_sim/__init__.py")


def build_wheel(source, directory):
    """Build from a clean source snapshot so deleted modules cannot survive in a wheel."""
    source, directory = Path(source), Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".wheel-source-", dir=directory) as temporary:
        snapshot = Path(temporary) / source.name
        copy_inputs(source, snapshot, ("pyproject.toml", "VERSION", "src", "README.md"))
        command([sys.executable, "-m", "build", "--installer", "uv", "--wheel",
                 "--outdir", directory, snapshot])


def image_available(image):
    return subprocess.run(["docker", "image", "inspect", image],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def files_available(value):
    return all(Path(path).exists() for path in value.values())


def generate_tasks(root, family, prepared, benchmark, *, identifiers=None, artifact_family=None):
    """Render the shared task set under generated/ using prepared images; artifact_family (default the
    prepared one) names its directory and ownership."""
    root = Path(root)
    family_name = Path(family.__file__).parent.name
    temporary_root = root / "generated"
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".task-generation-", dir=temporary_root) as temporary:
        destination = Path(temporary) / "taskset"
        family.generate(benchmark, family.task_source(), prepared["source"], prepared["deployment"],
                        destination, identifiers=identifiers, agent_image=prepared["agent_image"])
        published = publish(root, artifact_family or prepared.get("artifact_family", family_name), destination)
        manifest = destination / "layout-manifest.json"
        if manifest.is_file():
            target = Path(published["taskset"]) / manifest.name
            shutil.copy2(manifest, target)
            published["layout_manifest"] = str(target)
        return published


def build(out, name, make, valid=files_available):
    """Build a stage from the sources as they are now; earlier builds of it go once this one has succeeded."""
    artifacts = Path(out) / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=artifacts))
    result = make(directory)
    if not valid(result):
        raise ValueError(f"{name} did not produce all required artifacts; inspect {directory}")
    for earlier in artifacts.glob(f"{name}-*"):
        if earlier != directory:
            shutil.rmtree(earlier, ignore_errors=True)
    return result


def simulator_ready(value):
    if not files_available({key: value[key] for key in ("deployment", "source", "catalog")}):
        return False
    deployment = read_json(value["deployment"])
    return image_available(deployment["image"])


def simulator_owner(family, config=None):
    return "sim-kinex-sim-" + family.configuration(config).backend


def simulator_receipt(root, family, config=None):
    return Path(root) / ".local/simulators" / f"kinex-sim-{family.configuration(config).backend}" / "simulator.json"


def prepare_simulator(root, family, project, out=None, *, config=None):
    """Explicitly build the simulator base from the Kinex-Sim checkout as it is, independent of task images."""
    from .task_harness.sim_images import prepare_simulator as build_simulator

    root, project = Path(root).resolve(), Path(project).resolve()
    benchmark = family.configuration(config)
    ownership = simulator_owner(family, config)
    out = Path(out or simulator_receipt(root, family, config).parent)
    uv = shutil.which("uv")
    if not uv:
        raise ValueError("Install uv (also required by make install)")
    command(["docker", "info", "--format", "{{.ServerVersion}}"])
    with operation_lock(root):
        out = track_output(root, ownership, out)
        project = link_source(project, root / "third_party/kinex-sim", KINEX_SIM_REQUIRED)
        labels = image_labels(root, ownership)
        value = build(out / "builds", "simulator",
                      lambda directory: build_simulator(directory, backend=benchmark.backend, project=project,
                          uv=uv, tag=f"{image_prefix(root, ownership)}base:latest", labels=labels), simulator_ready)
        value = {"schema": "kinex-eval/simulator/2", "backend": benchmark.backend, "provider": "kinex-sim",
                 "source_revision": revision(project), **value, "ready": True}
        write_json(out / "simulator.json", value)
        return value


def load_simulator(root, family, path=None, *, config=None):
    path = Path(path or simulator_receipt(root, family, config))
    message = f"Build the simulator first: kinex-eval prepare-sim {Path(family.__file__).parent.name}"
    if not path.is_file():
        raise ValueError(message)
    value = read_json(path)
    if (not isinstance(value, dict) or value.get("schema") != "kinex-eval/simulator/2"
            or value.get("ready") is not True or value.get("provider") != "kinex-sim"
            or value.get("backend") != family.configuration(config).backend
            or not all(isinstance(value.get(key), str) and value[key]
                       for key in ("deployment", "source", "catalog", "source_revision"))):
        raise ValueError(f"Invalid simulator receipt. {message}")
    if not simulator_ready(value):
        raise ValueError(f"Simulator image or exports are missing. {message}")
    return value


def prepare(root, family, project, kinex, out=None, *, config=None, identifiers=None, simulator=None,
            variant=None, kinex_ref=None, extension_wheel=None):
    from .extensions import load
    from .task_harness.catalog import catalog
    from .task_harness.sim_runtime import validate_catalog

    root, project, kinex = (Path(p).resolve() for p in (root, project, kinex))
    family_name = Path(family.__file__).parent.name
    if variant is not None and not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", variant):
        raise ValueError("Variant must be a lowercase name without path separators")
    if kinex_ref and not variant:
        raise ValueError("--kinex-ref requires --variant to isolate generated tasks and images")
    benchmark = family.configuration(config)
    extension = load(benchmark.extension)
    if bool(extension) != bool(extension_wheel):
        raise ValueError("An extension config requires --extension-wheel; omit both for ordinary jobs")
    if extension and not variant:
        raise ValueError("Use an isolated --variant when preparing a runtime extension")
    ownership = f"{family_name}-{variant}" if variant else family_name
    out = Path(out or root / ".local/prepared" / ownership)
    if not catalog(family.task_source(), benchmark, identifiers):
        raise ValueError("No tasks selected; set --ids or provide a config with an active selection")
    uv = shutil.which("uv")
    if not uv:
        raise ValueError("Install uv (also required by make install)")
    command(["docker", "info", "--format", "{{.ServerVersion}}"])
    command(["docker", "compose", "version"])
    labels = image_labels(root, ownership)
    prefix = image_prefix(root, ownership)
    with operation_lock(root):
        base = load_simulator(root, family, simulator, config=config)
        validate_catalog(family.task_source(), benchmark, base["source"], identifiers)
        print(f"[prepare] Using simulator base {read_json(base['deployment'])['image']}",
              file=sys.stderr, flush=True)
        out = track_output(root, ownership, out)
        builds = out / "builds"
        project = link_source(project, root / "third_party/kinex-sim", KINEX_SIM_REQUIRED)
        kinex = freeze_kinex(kinex, out / "sources", ref=kinex_ref)
        for interface in ("srv/Now.srv", "srv/Wait.srv", "srv/Json.srv", "action/Json.action"):
            path = Path("custom_interfaces") / interface
            if ((kinex / "packages/core/assets/ros" / path).read_bytes()
                    != (project / "ros2" / path).read_bytes()):
                raise ValueError(f"Kinex and kinex-sim definitions differ for {interface}")
        wheels = {}
        for name, source, pattern, key in (
            ("sdk", project, "kinex_sim-*.whl", "sdk_wheel"),
            ("benchmark", root, "kinex_eval-*.whl", "bench_wheel"),
        ):
            def wheel(directory):
                build_wheel(source, directory)
                return {key: str(next(directory.glob(pattern)))}

            wheels.update(build(builds, f"{name}-wheel", wheel))
        task = build(builds, "task-image",
                     lambda directory: family.prepare_task_image(directory, deployment=base["deployment"],
                         sdk_wheel=wheels["sdk_wheel"], bench_wheel=wheels["bench_wheel"],
                         tag=f"{prefix}task:latest", labels=labels),
                     lambda value: files_available(value)
                         and image_available(read_json(value["deployment"])["image"]))
        agent = build(builds, "agent-image",
                      lambda directory: prepare_agent(directory, sdk_wheel=wheels["sdk_wheel"],
                          bench_wheel=wheels["bench_wheel"], kinex=kinex, uv=uv,
                          tag=f"{prefix}agent:latest", labels=labels),
                      lambda value: image_available(value["agent_image"]))
        value = {"schema": "kinex-eval/prepared/2", "provider": "kinex-sim",
                 "source_revision": revision(project),
                 "variant": variant, "artifact_family": ownership,
                 "benchmark_config": benchmark.as_dict(), "selected_ids": identifiers,
                 "kinex_revision": revision(kinex),
                 "kinex_source": read_json(kinex / ".kinex-eval-source.json"),
                 "kinex_version": read_json(kinex / "package.json").get("version"),
                 "simulator_image": read_json(base["deployment"])["image"],
                 "simulator_revision": base["source_revision"],
                 **{key: base[key] for key in ("source", "catalog")}, **task, **wheels, **agent}

        if extension:
            # The extension's images add its wheel, kept beside the prepared sources, to the owner and agent
            # images; like every other stage they are built from the inputs as they are now.
            frozen_wheel = out / "extension" / Path(extension_wheel).name
            if frozen_wheel.parent.exists():
                shutil.rmtree(frozen_wheel.parent)
            frozen_wheel.parent.mkdir()
            shutil.copy2(extension_wheel, frozen_wheel)
            extended = build(builds, "extension-images",
                lambda directory: extension.prepare_images(directory,
                    deployment=value["deployment"], agent_image=value["agent_image"],
                    wheel=frozen_wheel, kinex=kinex, tag=prefix, labels=labels),
                lambda result: image_available(result["agent_image"])
                    and image_available(read_json(result["deployment"])["image"]))
            value.update(extended, extension_wheel=str(frozen_wheel),
                         extension_wheel_sha256=digest(frozen_wheel))

        taskset = generate_tasks(root, family, value, benchmark, identifiers=identifiers)
        value.update(taskset, ready=True)
        write_json(out / "prepared.json", value)
        return value


def resolve_target(root, target):
    """Accept a family name, prepared directory, or directory of Harbor tasks."""
    target = Path(target)
    if (not target.is_absolute() and 1 <= len(target.parts) <= 2
            and re.fullmatch(r"task[0-9]{2}", target.parts[0])
            and (root / "tasks" / target.parts[0] / "build.py").is_file()):
        return root / "generated" / target
    receipt = target / "prepared.json"
    if receipt.is_file():
        prepared = read_json(receipt)
        if not prepared.get("ready") or "taskset" not in prepared:
            raise ValueError("Preparation is incomplete; rerun kinex-eval prepare")
        return Path(prepared["taskset"])
    return target
