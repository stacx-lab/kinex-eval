"""Build simulator bases explicitly, then prepare task images using those bases."""

import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from .agents.install import prepare_agent
from .artifacts import image_labels, image_prefix, operation_lock, track_output
from .io import digest, identity, read_json, revision, write_json
from .tasksets import publish
from .vendor import KINEX_INPUTS, ROBOENV_INPUTS, companions, copy_inputs, stage_source


def source_identity(root, names):
    """Hash owned build inputs, excluding interpreter and generated state."""
    root = Path(root)
    files = {}
    for name in names:
        path = root / name
        for item in sorted(path.rglob("*")) if path.is_dir() else [path]:
            generated = any(p in {"__pycache__", "build", ".venv", ".git"}
                            or p.endswith(".egg-info") for p in item.relative_to(root).parts)
            if item.is_file() and not generated and item.suffix != ".pyc":
                files[item.relative_to(root).as_posix()] = digest(item)
    return identity(files)


def command(argv, **kwargs):
    print("[prepare] " + " ".join(map(str, argv)), file=sys.stderr, flush=True)
    return subprocess.run(list(map(str, argv)), check=True, stdout=sys.stderr, **kwargs)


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
    """Render the shared task set into its family directory using prepared images."""
    root = Path(root)
    family_name = Path(family.__file__).parent.name
    temporary_root = root / ".local"
    temporary_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".task-generation-", dir=temporary_root) as temporary:
        destination = Path(temporary) / "taskset"
        definitions = family.prepare_tasks(Path(temporary) / "definitions", available=prepared["source"])
        family.generate(benchmark, definitions["source"], prepared["catalog"], prepared["deployment"],
                        destination, identifiers=identifiers,
                        agent_image=prepared["agent_image"])
        return publish(root, family_name, destination)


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


def ensure_bun(kinex, out):
    manager = read_json(kinex / "package.json").get("packageManager", "")
    if not re.fullmatch(r"bun@\d+\.\d+\.\d+", manager):
        raise ValueError("Kinex must pin its Bun version in packageManager")
    version = manager.split("@", 1)[1]
    local = out / "tools" / manager / "bin/bun"
    for candidate in (shutil.which("bun"), local):
        if candidate and Path(candidate).is_file():
            probe = subprocess.run([str(candidate), "--version"], capture_output=True, text=True)
            if probe.returncode == 0 and probe.stdout.strip() == version:
                return Path(candidate).resolve()
    machine = {"x86_64": "x64-baseline", "aarch64": "aarch64"}.get(platform.machine())
    if platform.system() != "Linux" or machine is None:
        raise ValueError("Preparation requires Linux x86_64 or aarch64")
    # Official release layout: https://bun.sh/install. Extract only the binary;
    # don't run an installer that changes the user's shell configuration.
    directory = local.parent.parent
    directory.mkdir(parents=True, exist_ok=True)
    target = f"bun-linux-{machine}"
    url = f"https://github.com/oven-sh/bun/releases/download/bun-v{version}/{target}.zip"
    archive_path = directory / "download.zip"
    with urllib.request.urlopen(url, timeout=60) as response, archive_path.open("wb") as output:
        shutil.copyfileobj(response, output)
    local.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive, archive.open(f"{target}/bun") as source:
        with local.open("wb") as output:
            shutil.copyfileobj(source, output)
    local.chmod(0o755)
    archive_path.unlink()
    probe = subprocess.run([str(local), "--version"], capture_output=True, text=True, check=True)
    if probe.stdout.strip() != version:
        raise ValueError("Installed Bun version differs from Kinex's pin")
    return local


def simulator_ready(value):
    if not files_available({key: value[key] for key in ("deployment", "source", "catalog")}):
        return False
    deployment = read_json(value["deployment"])
    return not deployment.get("mounts") and image_available(deployment["image"])


def simulator_owner(family, config=None):
    return "sim-" + family.configuration(config).backend


def simulator_receipt(root, family, config=None):
    return Path(root) / ".local/simulators" / family.configuration(config).backend / "simulator.json"


def prepare_simulator(root, family, project, out=None, *, config=None):
    """Explicitly build the infrequently changed simulator base, independent of task images."""
    root, project = Path(root).resolve(), Path(project).resolve()
    family_name = Path(family.__file__).parent.name
    benchmark = family.configuration(config)
    ownership = simulator_owner(family, config)
    out = Path(out or simulator_receipt(root, family, config).parent)
    uv = shutil.which("uv")
    if not uv:
        raise ValueError("Install uv (also required by make install)")
    command(["docker", "info", "--format", "{{.ServerVersion}}"])
    with operation_lock(root):
        out = track_output(root, ownership, out)
        project = stage_source(project, root / "third_party/RoboEnv", ROBOENV_INPUTS,
                               ("pyproject.toml", "runtime/pyproject.toml", "upstreams.lock.json"))
        labels = image_labels(root, ownership)
        inputs = {"backend": benchmark.backend, "labels": labels,
                  "sources": source_identity(project, ROBOENV_INPUTS), "uv": digest(uv),
                  "builder": source_identity(root, [f"tasks/{family_name}/simulator.py",
                      f"tasks/{family_name}/assets.py", f"tasks/{family_name}/_template/simulator"])}
        value = stage(out / "builds", "simulator", inputs,
                      lambda directory: family.prepare_simulator(directory, project=project, uv=uv,
                          tag=f"{image_prefix(root, ownership)}base:{identity(inputs)[:16]}",
                          labels=labels), simulator_ready)
        value = {"schema": "rlebench/simulator/1", "backend": benchmark.backend,
                 "roboenv_revision": revision(project), **value, "ready": True}
        write_json(out / "simulator.json", value)
        return value


def load_simulator(root, family, path=None, *, config=None):
    path = Path(path or simulator_receipt(root, family, config))
    message = f"Build the simulator first: rlebench prepare-sim {Path(family.__file__).parent.name}"
    if not path.is_file():
        raise ValueError(message)
    value = read_json(path)
    if (not isinstance(value, dict) or value.get("schema") != "rlebench/simulator/1"
            or value.get("ready") is not True
            or value.get("backend") != family.configuration(config).backend
            or not all(isinstance(value.get(key), str) and value[key]
                       for key in ("deployment", "source", "catalog", "roboenv_revision"))):
        raise ValueError(f"Invalid simulator receipt. {message}")
    if not simulator_ready(value):
        raise ValueError(f"Simulator image or exports are missing. {message}")
    return value


def prepare(root, family, project, kinex, out=None, *, config=None, identifiers=None, simulator=None):
    root, project, kinex = (Path(p).resolve() for p in (root, project, kinex))
    family_name = Path(family.__file__).parent.name
    out = Path(out or root / ".local/prepared" / family_name)
    benchmark = family.configuration(config)
    from .roboenv import catalog

    catalog(family.task_source(), benchmark, identifiers)
    uv = shutil.which("uv")
    if not uv:
        raise ValueError("Install uv (also required by make install)")
    command(["docker", "info", "--format", "{{.ServerVersion}}"])
    command(["docker", "compose", "version"])
    scratch = root / "third_party"
    labels = image_labels(root, family_name)
    prefix = image_prefix(root, family_name)
    with operation_lock(root):
        base = load_simulator(root, family, simulator, config=config)
        print(f"[prepare] Using simulator base {read_json(base['deployment'])['image']}",
              file=sys.stderr, flush=True)
        out = track_output(root, family_name, out)
        cache = out / "builds"
        project, kinex = companions(root, project, kinex)
        bun = ensure_bun(kinex, scratch)
        inputs = {
            "sdk": source_identity(project, ["pyproject.toml", "src", "README.md"]),
            "benchmark": source_identity(root, ["pyproject.toml", "src", "README.md"]),
        }

        wheels = {}
        for name, source, pattern, key in (
            ("sdk", project, "roboenv-*.whl", "sdk_wheel"),
            ("benchmark", root, "rlebench2-*.whl", "bench_wheel"),
        ):
            def wheel(directory):
                build_wheel(source, directory)
                return {key: str(next(directory.glob(pattern)))}

            wheels.update(stage(cache, f"{name}-wheel", {
                "source": inputs[name], "builder": digest(Path(__file__)),
            }, wheel))
        task_inputs = {"base": read_json(base["deployment"]), "labels": labels,
                       "wheels": {key: digest(value) for key, value in wheels.items()},
                       "recipe": source_identity(root / "tasks" / family_name,
                           ["image.py", "harness/coordinator.py", "_template/task"])}
        task = stage(cache, "task-image", task_inputs,
                     lambda directory: family.prepare_task_image(directory, deployment=base["deployment"],
                         sdk_wheel=wheels["sdk_wheel"], bench_wheel=wheels["bench_wheel"],
                         tag=f"{prefix}task:{identity(task_inputs)[:16]}", labels=labels),
                     lambda value: files_available(value)
                         and image_available(read_json(value["deployment"])["image"]))
        agent_inputs = {"labels": labels, "wheels": {k: digest(v) for k, v in wheels.items()},
                        "kinex": source_identity(kinex, KINEX_INPUTS),
                        "bun": digest(bun), "uv": digest(uv),
                        "recipe": source_identity(root, ["src/rlebench2/agents"])}
        agent = stage(cache, "agent-image", agent_inputs,
                      lambda directory: prepare_agent(directory, sdk_wheel=wheels["sdk_wheel"],
                          bench_wheel=wheels["bench_wheel"], kinex=kinex, bun=bun, uv=uv,
                          tag=f"{prefix}agent:{identity(agent_inputs)[:16]}", labels=labels),
                      lambda value: image_available(value["agent_image"]))
        value = {"schema": "rlebench/prepared/1", "roboenv_revision": revision(project),
                 "kinex_revision": revision(kinex),
                 "simulator_image": read_json(base["deployment"])["image"],
                 "simulator_revision": base["roboenv_revision"],
                 **{key: base[key] for key in ("source", "catalog")}, **task, **wheels, **agent}

        taskset = generate_tasks(root, family, value, benchmark, identifiers=identifiers)
        value.update(taskset, ready=True)
        write_json(out / "prepared.json", value)
        return value


def resolve_target(root, target):
    """Accept a family name, prepared directory, or directory of Harbor tasks."""
    target = Path(target)
    if not target.is_absolute() and (root / "tasks" / target).is_dir():
        return root / "tasks" / target
    receipt = target / "prepared.json"
    if receipt.is_file():
        prepared = read_json(receipt)
        if not prepared.get("ready") or "taskset" not in prepared:
            raise ValueError("Preparation is incomplete; rerun rlebench prepare")
        return Path(prepared["taskset"])
    return target
