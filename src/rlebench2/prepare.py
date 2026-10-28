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
from .vendor import (
    KINEX_INPUTS,
    ROBOBRIDGE_INPUTS,
    ROBOENV_INPUTS,
    ROSBRIDGE_INPUTS,
    companions,
    copy_inputs,
    freeze_kinex,
    stage_source,
)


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
        copy_inputs(source, snapshot, ("pyproject.toml", "src", "README.md"))
        command([sys.executable, "-m", "build", "--no-isolation", "--wheel",
                 "--outdir", directory, snapshot])


def image_available(image):
    return subprocess.run(["docker", "image", "inspect", image],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def files_available(value):
    return all(Path(path).exists() for path in value.values())


def generate_tasks(root, family, prepared, benchmark, *, identifiers=None):
    """Render the shared task set under generated/ using prepared images."""
    root = Path(root)
    family_name = Path(family.__file__).parent.name
    temporary_root = root / "generated"
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".task-generation-", dir=temporary_root) as temporary:
        destination = Path(temporary) / "taskset"
        if benchmark.provider == "rosbridge":
            from .task_harness.ros_runtime import validate_catalog
            validate_catalog(family.task_source(), benchmark, prepared["source"], identifiers)
            definitions = {"source": family.task_source()}
        else:
            definitions = family.prepare_tasks(Path(temporary) / "definitions", available=prepared["source"])
        family.generate(benchmark, definitions["source"], prepared["catalog"], prepared["deployment"],
                        destination, identifiers=identifiers,
                        agent_image=prepared["agent_image"])
        return publish(root, prepared.get("artifact_family", family_name), destination)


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


def simulator_owner(family, config=None, provider=None):
    benchmark = family.configuration(config).with_provider(provider)
    return "sim-" + (benchmark.provider + "-" if benchmark.provider != "roboenv" else "") + benchmark.backend


def simulator_receipt(root, family, config=None, provider=None):
    benchmark = family.configuration(config).with_provider(provider)
    namespace = (benchmark.provider + "-" if benchmark.provider != "roboenv" else "") + benchmark.backend
    return Path(root) / ".local/simulators" / namespace / "simulator.json"


def prepare_simulator(root, family, project, out=None, *, config=None, provider=None):
    """Explicitly build the infrequently changed simulator base, independent of task images."""
    root, project = Path(root).resolve(), Path(project).resolve()
    family_name = Path(family.__file__).parent.name
    benchmark = family.configuration(config).with_provider(provider)
    source_inputs = {"roboenv": ROBOENV_INPUTS, "robobridge": ROBOBRIDGE_INPUTS,
                     "rosbridge": ROSBRIDGE_INPUTS}[benchmark.provider]
    companion = "RoboEnv" if benchmark.provider == "roboenv" else benchmark.provider
    ownership = simulator_owner(family, config, provider)
    out = Path(out or simulator_receipt(root, family, config, provider).parent)
    uv = shutil.which("uv")
    if not uv:
        raise ValueError("Install uv (also required by make install)")
    command(["docker", "info", "--format", "{{.ServerVersion}}"])
    with operation_lock(root):
        out = track_output(root, ownership, out)
        original_project = project
        project = stage_source(project, root / "third_party" / companion, source_inputs,
                               (("pyproject.toml", "pixi.lock") if benchmark.provider == "rosbridge"
                                else ("pyproject.toml", "runtime/pyproject.toml", "upstreams.lock.json")),
                               dereference=benchmark.provider == "rosbridge")
        labels = image_labels(root, ownership)
        inputs = {"backend": benchmark.backend, "labels": labels,
                  "sources": source_identity(project, source_inputs), "provider": benchmark.provider, "uv": digest(uv),
                  "builder": source_identity(root, getattr(family, "simulator_inputs", [
                      f"tasks/{family_name}/build.py"]))}
        extra = {"asset_project": original_project} if benchmark.provider == "robobridge" else {}
        build_simulator = family.prepare_simulator
        if benchmark.provider == "rosbridge":
            from functools import partial

            from .task_harness.ros_images import prepare_simulator as build_ros_simulator
            build_simulator = partial(build_ros_simulator, backend=benchmark.backend)
            inputs["builder"] = source_identity(root, ["src/rlebench2/task_harness/ros_images.py",
                "src/rlebench2/task_harness/templates/simulator/10_nvidia.json",
                "src/rlebench2/task_harness/templates/simulator/nvidia_icd.json"])
            extra = {"asset_project": original_project}
        value = stage(out / "builds", "simulator", inputs,
                      lambda directory: build_simulator(directory, project=project, uv=uv,
                          tag=f"{image_prefix(root, ownership)}base:{identity(inputs)[:16]}",
                          labels=labels, **extra), simulator_ready)
        value = {"schema": "rlebench/simulator/1", "backend": benchmark.backend,
                 "provider": benchmark.provider, "source_revision": revision(project),
                 "source_content_sha256": inputs["sources"],
                 "roboenv_revision": revision(project), **value, "ready": True}
        write_json(out / "simulator.json", value)
        return value


def load_simulator(root, family, path=None, *, config=None, provider=None):
    path = Path(path or simulator_receipt(root, family, config, provider))
    message = f"Build the simulator first: rlebench prepare-sim {Path(family.__file__).parent.name}"
    if not path.is_file():
        raise ValueError(message)
    value = read_json(path)
    if (not isinstance(value, dict) or value.get("schema") != "rlebench/simulator/1"
            or value.get("ready") is not True
            or value.get("backend") != family.configuration(config).backend
            or value.get("provider", "roboenv") != family.configuration(config).with_provider(provider).provider
            or not all(isinstance(value.get(key), str) and value[key]
                       for key in ("deployment", "source", "catalog", "roboenv_revision"))):
        raise ValueError(f"Invalid simulator receipt. {message}")
    if not simulator_ready(value):
        raise ValueError(f"Simulator image or exports are missing. {message}")
    return value


def prepare(root, family, project, kinex, out=None, *, config=None, identifiers=None, simulator=None,
            variant=None, kinex_ref=None, provider=None, extension_wheel=None):
    root, project, kinex = (Path(p).resolve() for p in (root, project, kinex))
    family_name = Path(family.__file__).parent.name
    if variant is not None and not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", variant):
        raise ValueError("Variant must be a lowercase name without path separators")
    if kinex_ref and not variant:
        raise ValueError("--kinex-ref requires --variant to isolate generated tasks and images")
    benchmark = family.configuration(config).with_provider(provider)
    from .extensions import load
    extension = load(benchmark.extension)
    if bool(extension) != bool(extension_wheel):
        raise ValueError("An extension config requires --extension-wheel; omit both for ordinary jobs")
    if extension and not variant:
        raise ValueError("Use an isolated --variant when preparing a runtime extension")
    if benchmark.provider == "rosbridge" and variant is None:
        variant = "rosbridge"
    ownership = f"{family_name}-{variant}" if variant else family_name
    out = Path(out or root / ".local/prepared" / ownership)
    from .roboenv import catalog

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
        base = load_simulator(root, family, simulator, config=config, provider=provider)
        print(f"[prepare] Using simulator base {read_json(base['deployment'])['image']}",
              file=sys.stderr, flush=True)
        out = track_output(root, ownership, out)
        cache = out / "builds"
        if benchmark.provider == "rosbridge":
            project = stage_source(project, root / "third_party/rosbridge", ROSBRIDGE_INPUTS,
                                   ("pyproject.toml", "pixi.lock"), dereference=True)
            kinex = freeze_kinex(kinex, out / "sources", ref=kinex_ref)
        elif benchmark.provider == "robobridge":
            project = stage_source(project, root / "third_party/robobridge", ROBOBRIDGE_INPUTS,
                                   ("pyproject.toml", "runtime/pyproject.toml", "upstreams.lock.json"))
            if variant:
                kinex = freeze_kinex(kinex, out / "sources", ref=kinex_ref)
            else:
                kinex = stage_source(kinex, root / "third_party/kinex", KINEX_INPUTS,
                                     ("package.json", "package-lock.json", ".nvmrc", "packages/core/package.json"))
        elif variant:
            project = stage_source(project, root / "third_party/RoboEnv", ROBOENV_INPUTS,
                                   ("pyproject.toml", "runtime/pyproject.toml", "upstreams.lock.json"))
            kinex = freeze_kinex(kinex, out / "sources", ref=kinex_ref)
        else:
            project, kinex = companions(root, project, kinex)
        if benchmark.provider == "rosbridge":
            if base.get("source_content_sha256") != source_identity(project, ROSBRIDGE_INPUTS):
                raise ValueError("rosbridge simulator sources changed; rerun prepare-sim --provider rosbridge")
            wait = "kinex_interfaces/srv/Wait.srv"
            if ((kinex / "packages/core/assets/ros" / wait).read_bytes()
                    != (project / "ros2" / wait).read_bytes()):
                raise ValueError("Kinex and rosbridge Wait service definitions differ")
        kinex_version = read_json(kinex / "package.json").get("version")
        inputs = {
            "sdk": source_identity(project, ["pyproject.toml", "src", "README.md"]),
            "runtime": (source_identity(project, ROSBRIDGE_INPUTS) if benchmark.provider == "rosbridge"
                        else source_identity(project / "runtime", ["pyproject.toml", "src", "README.md"])),
            "benchmark": source_identity(root, ["pyproject.toml", "src", "README.md"]),
        }

        wheel_prefix = benchmark.provider
        wheels = {}
        for name, source, pattern, key in (
            ("sdk", project, f"{wheel_prefix}-*.whl", "sdk_wheel"),
            ("runtime", project / "runtime", f"{wheel_prefix}_runtime-*.whl", "runtime_wheel"),
            ("benchmark", root, "rlebench2-*.whl", "bench_wheel"),
        ):
            if name == "runtime" and benchmark.provider == "rosbridge":
                continue
            def wheel(directory):
                build_wheel(source, directory)
                return {key: str(next(directory.glob(pattern)))}

            wheels.update(stage(cache, f"{name}-wheel", {
                "source": inputs[name], "builder": digest(Path(__file__)),
            }, wheel))
        task_inputs = {"base": read_json(base["deployment"]), "labels": labels,
                       "wheels": {key: digest(value) for key, value in wheels.items()},
                       "recipe": source_identity(root, [f"tasks/{family_name}/build.py",
                           "src/rlebench2/task_harness/images.py", "src/rlebench2/task_harness/templates"])}
        task = stage(cache, "task-image", task_inputs,
                     lambda directory: family.prepare_task_image(directory, deployment=base["deployment"],
                         sdk_wheel=wheels["sdk_wheel"], bench_wheel=wheels["bench_wheel"],
                         runtime_wheel=wheels.get("runtime_wheel"),
                         tag=f"{prefix}task:{identity(task_inputs)[:16]}", labels=labels),
                     lambda value: files_available(value)
                         and image_available(read_json(value["deployment"])["image"]))
        agent_inputs = {"labels": labels, "wheels": {k: digest(wheels[k])
                                                   for k in ("sdk_wheel", "bench_wheel")},
                        "kinex": source_identity(kinex, KINEX_INPUTS),
                        "uv": digest(uv),
                        "recipe": source_identity(root, ["src/rlebench2/agent_adapters"])}
        agent = stage(cache, "agent-image", agent_inputs,
                      lambda directory: prepare_agent(directory, sdk_wheel=wheels["sdk_wheel"],
                          bench_wheel=wheels["bench_wheel"], kinex=kinex, uv=uv,
                          ros=benchmark.provider == "rosbridge",
                          tag=f"{prefix}agent:{identity(agent_inputs)[:16]}", labels=labels),
                      lambda value: image_available(value["agent_image"]))
        value = {"schema": "rlebench/prepared/1", "roboenv_revision": revision(project),
                 "provider": benchmark.provider, "source_revision": revision(project),
                 "variant": variant, "artifact_family": ownership,
                 "benchmark_config": benchmark.as_dict(), "selected_ids": identifiers,
                 "build_inputs": {**inputs, "kinex": agent_inputs["kinex"]},
                 "kinex_revision": revision(kinex),
                 "kinex_source": read_json(kinex / ".rlebench-source.json") if variant else {
                     "revision": revision(kinex), "mode": "companion",
                     "content_sha256": source_identity(kinex, KINEX_INPUTS)},
                 "kinex_version": kinex_version,
                 "simulator_image": read_json(base["deployment"])["image"],
                 "simulator_revision": base["roboenv_revision"],
                 **{key: base[key] for key in ("source", "catalog")}, **task, **wheels, **agent}

        if extension:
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
                lambda value: image_available(value["agent_image"])
                    and image_available(read_json(value["deployment"])["image"]))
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
            raise ValueError("Preparation is incomplete; rerun rlebench prepare")
        return Path(prepared["taskset"])
    return target
