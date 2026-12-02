"""Build simulator bases explicitly, then prepare task images using those bases."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .agent_adapters.image import prepare_agent
from .artifacts import image_labels, image_prefix, operation_lock, track_output
from .io import command, digest, identity, read_json, revision, write_json
from .tasksets import publish
from .vendor import KINEX_INPUTS, KINEX_SIM_INPUTS, copy_inputs, freeze_kinex, stage_source

KINEX_SIM_REQUIRED = ("pyproject.toml", "VERSION", "pixi.lock", "src/kinex_sim/__init__.py")


def source_identity(root, names):
    """Hash owned build inputs, excluding interpreter and generated state."""
    root = Path(root)
    files = {}
    def generated(name):
        return (name in {"__pycache__", "build", "dist", "node_modules", ".venv", ".git"}
                or name.endswith(".egg-info"))
    for name in names:
        path = root / name
        entries = []
        if path.is_dir():
            # Preserve the existing no-directory-symlink-following identity,
            # but prune NFS dependency trees before traversing them.
            for folder, directories, filenames in os.walk(path):
                directories[:] = [entry for entry in directories if not generated(entry)]
                entries.extend(Path(folder) / entry for entry in filenames)
        else:
            entries = [path]
        for item in sorted(entries):
            if (item.is_file() and not any(generated(p) for p in item.relative_to(root).parts)
                    and item.suffix != ".pyc"):
                files[item.relative_to(root).as_posix()] = digest(item)
    return identity(files)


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


def stage(out, name, inputs, build, valid=files_available):
    """Publish a cache receipt only after this stage has succeeded and verified."""
    key = identity(inputs)
    receipt = out / "cache" / f"{name}-{key}.json"
    if receipt.exists():
        result = read_json(receipt)
        if valid(result):
            print(f"[prepare] Reusing {name}", file=sys.stderr, flush=True)
            return result
    artifacts = out / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix=f"{name}-{key[:12]}-", dir=artifacts))
    result = build(directory)
    if not valid(result):
        raise ValueError(f"{name} did not produce all required artifacts; inspect {directory}")
    write_json(receipt, result)
    return result


def simulator_ready(value):
    if not files_available({key: value[key] for key in ("deployment", "source", "catalog")}):
        return False
    deployment = read_json(value["deployment"])
    return not deployment.get("mounts") and image_available(deployment["image"])


def simulator_owner(family, config=None):
    return "sim-kinex-sim-" + family.configuration(config).backend


def simulator_receipt(root, family, config=None):
    return Path(root) / ".local/simulators" / f"kinex-sim-{family.configuration(config).backend}" / "simulator.json"


def prepare_simulator(root, family, project, out=None, *, config=None):
    """Explicitly build the infrequently changed simulator base, independent of task images."""
    from .task_harness.ros_images import SIMULATOR_INPUTS
    from .task_harness.ros_images import prepare_simulator as build_simulator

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
        original_project = project
        project = stage_source(project, root / "third_party/kinex-sim", KINEX_SIM_INPUTS,
                               KINEX_SIM_REQUIRED, dereference=True)
        labels = image_labels(root, ownership)
        inputs = {"backend": benchmark.backend, "labels": labels, "provider": "kinex-sim",
                  "sources": source_identity(project, KINEX_SIM_INPUTS), "uv": digest(uv),
                  "builder": source_identity(root, SIMULATOR_INPUTS)}
        value = stage(out / "builds", "simulator", inputs,
                      lambda directory: build_simulator(directory, backend=benchmark.backend, project=project,
                          uv=uv, tag=f"{image_prefix(root, ownership)}base:{identity(inputs)[:16]}",
                          labels=labels, asset_project=original_project), simulator_ready)
        value = {"schema": "kinex-eval/simulator/2", "backend": benchmark.backend, "provider": "kinex-sim",
                 "source_revision": revision(project), "source_content_sha256": inputs["sources"],
                 **value, "ready": True}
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
    from .task_harness.ros_runtime import validate_catalog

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
        cache = out / "builds"
        project = stage_source(project, root / "third_party/kinex-sim", KINEX_SIM_INPUTS,
                               KINEX_SIM_REQUIRED, dereference=True)
        kinex = freeze_kinex(kinex, out / "sources", ref=kinex_ref)
        if base.get("source_content_sha256") != source_identity(project, KINEX_SIM_INPUTS):
            raise ValueError("kinex-sim simulator sources changed; rerun prepare-sim")
        for interface in ("srv/Now.srv", "srv/Wait.srv", "srv/Json.srv", "action/Json.action"):
            path = Path("custom_interfaces") / interface
            if ((kinex / "packages/core/assets/ros" / path).read_bytes()
                    != (project / "ros2" / path).read_bytes()):
                raise ValueError(f"Kinex and kinex-sim definitions differ for {interface}")
        inputs = {
            "sdk": source_identity(project, ["pyproject.toml", "VERSION", "src", "README.md"]),
            "runtime": source_identity(project, KINEX_SIM_INPUTS),
            "benchmark": source_identity(root, ["pyproject.toml", "src", "README.md"]),
        }
        wheels = {}
        for name, source, pattern, key in (
            ("sdk", project, "kinex_sim-*.whl", "sdk_wheel"),
            ("benchmark", root, "kinex_eval-*.whl", "bench_wheel"),
        ):
            def wheel(directory):
                build_wheel(source, directory)
                return {key: str(next(directory.glob(pattern)))}

            wheels.update(stage(cache, f"{name}-wheel", {
                "source": inputs[name], "builder": digest(Path(__file__)),
            }, wheel))
        task_inputs = {"base": read_json(base["deployment"]), "labels": labels,
                       "wheels": {key: digest(value) for key, value in wheels.items()},
                       "recipe": source_identity(root, [f"tasks/{family_name}/build.py",
                           "src/kinex_eval/task_harness/images.py", "src/kinex_eval/task_harness/templates"])}
        task = stage(cache, "task-image", task_inputs,
                     lambda directory: family.prepare_task_image(directory, deployment=base["deployment"],
                         sdk_wheel=wheels["sdk_wheel"], bench_wheel=wheels["bench_wheel"],
                         tag=f"{prefix}task:{identity(task_inputs)[:16]}", labels=labels),
                     lambda value: files_available(value)
                         and image_available(read_json(value["deployment"])["image"]))
        agent_inputs = {"labels": labels, "wheels": {k: digest(wheels[k])
                                                   for k in ("sdk_wheel", "bench_wheel")},
                        "kinex": source_identity(kinex, KINEX_INPUTS),
                        "uv": digest(uv),
                        "recipe": source_identity(root, ["src/kinex_eval/agent_adapters"])}
        agent = stage(cache, "agent-image", agent_inputs,
                      lambda directory: prepare_agent(directory, sdk_wheel=wheels["sdk_wheel"],
                          bench_wheel=wheels["bench_wheel"], kinex=kinex, uv=uv,
                          tag=f"{prefix}agent:{identity(agent_inputs)[:16]}", labels=labels),
                      lambda value: image_available(value["agent_image"]))
        value = {"schema": "kinex-eval/prepared/2", "provider": "kinex-sim",
                 "source_revision": revision(project),
                 "variant": variant, "artifact_family": ownership,
                 "benchmark_config": benchmark.as_dict(), "selected_ids": identifiers,
                 "build_inputs": {**inputs, "kinex": agent_inputs["kinex"]},
                 "kinex_revision": revision(kinex),
                 "kinex_source": read_json(kinex / ".kinex-eval-source.json"),
                 "kinex_version": read_json(kinex / "package.json").get("version"),
                 "simulator_image": read_json(base["deployment"])["image"],
                 "simulator_revision": base["source_revision"],
                 **{key: base[key] for key in ("source", "catalog")}, **task, **wheels, **agent}

        if extension:
            # The extension's images add its frozen wheel to the owner and agent images.
            frozen_wheel = out / "extension" / Path(extension_wheel).name
            frozen_wheel.parent.mkdir(exist_ok=True)
            if frozen_wheel.exists() and digest(frozen_wheel) != digest(extension_wheel):
                raise ValueError("Extension wheel changed; use a new isolated variant")
            if not frozen_wheel.exists():
                shutil.copy2(extension_wheel, frozen_wheel)
            extension_inputs = {"owner_image": read_json(value["deployment"])["image"],
                                "agent_image": value["agent_image"],
                                "wheel_sha256": digest(frozen_wheel),
                                "extension": benchmark.extension}
            extended = stage(cache, "extension-images", extension_inputs,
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
