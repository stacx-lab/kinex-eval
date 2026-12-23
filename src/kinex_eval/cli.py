"""Prepare, run and report Kinex evaluations on kinex-sim benchmarks."""

import argparse
import importlib.metadata
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import family_loader, providers
from .io import read_json, write_json


def parser():
    root = argparse.ArgumentParser(prog="kinex-eval", description=__doc__)
    root.add_argument("--repo", type=Path)
    commands = root.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list")
    listing.add_argument("family", nargs="?")
    sim = commands.add_parser("prepare-sim", help="Build the shared simulator base explicitly")
    sim.add_argument("family")
    sim.add_argument("--kinex-sim", type=Path, default=Path("../kinex-sim"),
                     help="Kinex-Sim checkout that third_party/kinex-sim links to")
    sim.add_argument("--out", type=Path, help="Default: .local/simulators/kinex-sim-BACKEND")
    sim.add_argument("--config", type=Path)
    sim_clean = commands.add_parser("clean-sim", help="Remove the simulator base; preserve third_party")
    sim_clean.add_argument("family")
    sim_clean.add_argument("--dry-run", action="store_true")
    prep = commands.add_parser("prepare", help="Build task images using an existing simulator base")
    prep.add_argument("family")
    prep.add_argument("--kinex-sim", type=Path, default=Path("../kinex-sim"),
                      help="Accepted for compatibility. Select the checkout and assets at prepare-sim time.")
    prep.add_argument("--kinex", type=Path, default=Path("../kinex"), help="Kinex source to freeze")
    prep.add_argument("--variant", help="Isolate prepared directory, generated tasks, images and source")
    prep.add_argument("--kinex-ref", help="Freeze this Git revision; requires --variant; default freezes workspace")
    prep.add_argument("--out", type=Path, help="Default: .local/prepared/FAMILY")
    prep.add_argument("--config", type=Path)
    prep.add_argument("--ids", nargs="+")
    prep.add_argument("--simulator", type=Path, help="Explicit simulator.json receipt")
    prep.add_argument("--extension-wheel", type=Path,
                      help="Frozen wheel of the config's runtime extension, installed in owner and agent images")
    cleaning = commands.add_parser("clean", help="Remove task outputs/images; preserve simulator base and third_party")
    cleaning.add_argument("family")
    cleaning.add_argument("--variant")
    cleaning.add_argument("--dry-run", action="store_true", help="List cleanup targets without removing them")
    generation = commands.add_parser("generate")
    generation.add_argument("family")
    generation.add_argument("--prepared", type=Path, required=True)
    generation.add_argument("--config", type=Path)
    generation.add_argument("--ids", nargs="+")
    run = commands.add_parser("run", epilog=(
        "kinex-sim options: --sim-KEY VALUE... passes KEY to kinex-sim for each episode, e.g. --sim-config v10, "
        "--sim-seed 20 21, --sim-execution-mode realtime, or a simulator's scene options such as --sim-layout-id 3; "
        "several values of a key run every combination. Endpoints: ") + ", ".join(providers.ENDPOINTS)
        + "; or none, for any other provider/model Pi knows.")
    run.add_argument("taskset", type=Path, nargs="+", help="Families, task directories, or prepared directories")
    run.add_argument("-m", "--model", required=True, help="provider/model")
    run.add_argument("-e", "--endpoint", help="Model endpoint and credentials, e.g. openai/codex")
    run.add_argument("--agent-config", type=Path)
    run.add_argument("--reasoning-effort", help="Override the agent's reasoning effort")
    run.add_argument("--service-tier", choices=("default", "priority"),
                     help="OpenAI service tier; priority is OpenAI's fast mode")
    placement = run.add_mutually_exclusive_group()
    placement.add_argument("--device", nargs="+", help="cpu | cuda:N [cuda:M ...]; default cuda:0")
    placement.add_argument("--gpu", help="Alias for --device cuda:N")
    run.add_argument("--ids", nargs="+")
    run.add_argument("--instructions", choices=("catalog", "native"),
                     help="Required for families that offer both: the reviewed goal or the native instruction")
    run.add_argument("--jobs", type=int, default=1, help="Concurrent trials: in total on CPU, per device on a CUDA device pool")
    run.add_argument("-o", "--jobs-dir", type=Path, default=Path("jobs"))
    run.add_argument("--name", "--job-name", default=None)
    run.add_argument("--dry-run", action="store_true")
    report = commands.add_parser("summarize")
    report.add_argument("jobs", type=Path)
    report.add_argument("--out", type=Path)
    doctor = commands.add_parser("doctor")
    doctor.add_argument("--docker", action="store_true")
    return root


def execute(args):
    if args.command == "doctor":
        versions = {}
        for package in ("kinex_eval", "kinex-sim", "harbor"):
            try:
                versions[package] = importlib.metadata.version(package)
            except importlib.metadata.PackageNotFoundError:
                versions[package] = None
        result = {"packages": versions, "tools": {k: shutil.which(k) for k in ("docker", "uv", "harbor")}}
        if args.docker:
            probe = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"],
                                   capture_output=True, text=True, timeout=30)
            result["docker"] = {"ready": probe.returncode == 0, "detail": probe.stdout or probe.stderr}
        return result
    if args.command == "run":
        from .prepare import resolve_target
        from .runner import run

        root = family_loader.repository(args.repo)
        taskset = [resolve_target(root, target) for target in args.taskset]
        return run(taskset, model=args.model,
                   agent_config=args.agent_config, endpoint=args.endpoint,
                   reasoning_effort=args.reasoning_effort, service_tier=args.service_tier,
                   gpu=args.gpu or "0", devices=args.device, concurrency=args.jobs, jobs=args.jobs_dir,
                   name=args.name or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"),
                   identifiers=args.ids, dry_run=args.dry_run, extra=getattr(args, "extra", ()),
                   sim=getattr(args, "sim", None), instructions=args.instructions)
    if args.command == "summarize":
        from .report import summarize

        return summarize(args.jobs, args.out)
    root = family_loader.repository(args.repo)
    if args.command == "list" and not args.family:
        return {"families": sorted(p.parent.name for p in (root / "tasks").glob("*/manifest.yaml"))}
    family = family_loader.load(root, args.family)
    if args.command == "prepare-sim":
        from .prepare import prepare_simulator

        project = args.kinex_sim if args.kinex_sim.is_absolute() else root / args.kinex_sim
        return prepare_simulator(root, family, project, args.out, config=args.config)
    if args.command == "clean-sim":
        from .artifacts import clean
        from .prepare import simulator_owner

        return clean(root, simulator_owner(family), dry_run=args.dry_run)
    if args.command == "clean":
        from .artifacts import clean

        if args.variant and ("/" in args.variant or ".." in args.variant):
            raise ValueError("Invalid variant")
        return clean(root, f"{args.family}-{args.variant}" if args.variant else args.family,
                     dry_run=args.dry_run)
    if args.command == "list":
        from .task_harness.catalog import catalog

        config = family.configuration()
        return {**config.as_dict(), "tasks": [t["id"] for t, _ in catalog(family.task_source(), config)]}
    if args.command == "prepare":
        from .prepare import prepare

        project = args.kinex_sim if args.kinex_sim.is_absolute() else root / args.kinex_sim
        kinex = args.kinex if args.kinex.is_absolute() else root / args.kinex
        return prepare(root, family, project, kinex, args.out,
                       config=args.config, identifiers=args.ids, simulator=args.simulator,
                       variant=args.variant, kinex_ref=args.kinex_ref, extension_wheel=args.extension_wheel)
    prepared = read_json(args.prepared)
    from .artifacts import operation_lock
    from .prepare import generate_tasks
    from .task_harness.benchmark_config import Benchmark
    from .tasksets import discover

    benchmark = (Benchmark.from_dict(prepared["benchmark_config"])
                 if args.config is None else family.configuration(args.config))
    if benchmark.extension != prepared["benchmark_config"].get("extension"):
        raise ValueError("Runtime extension changed; prepare a new isolated variant")
    with operation_lock(root):
        result = generate_tasks(root, family, prepared, benchmark, identifiers=args.ids)
        write_json(args.prepared, {**prepared, **result})
        return {**result, "tasks": discover(result["taskset"])}


def sim_arguments(argv):
    """Split `--sim-KEY VALUE...` out of a run's arguments: {key: [values]}, the kinex-sim options the run passes
    through (--sim-config, --sim-seed, --sim-execution-mode, a simulator's scene options such as --sim-layout-id,
    ...). A key with several values runs every combination; one without a value is true."""
    rest, options, index = [], {}, 0
    while index < len(argv):
        token = argv[index]
        index += 1
        if not token.startswith("--sim-"):
            rest.append(token)
            continue
        name, separator, inline = token[6:].partition("=")
        values = [inline] if separator else []
        while (not separator and index < len(argv)
               and (not argv[index].startswith("-") or re.fullmatch(r"-\d+(\.\d+)?", argv[index]))):
            values.append(argv[index])
            index += 1
        if not re.fullmatch(r"[a-z][a-z0-9-]*", name) or name in options:
            raise ValueError(f"Invalid or repeated kinex-sim option {token}")
        if name == "config":
            # Configuration names are opaque strings, even when they look like JSON.
            if not values or any(not value.strip() for value in values):
                raise ValueError("--sim-config requires a configuration name")
            options[name] = values
            continue
        parsed = []
        for value in values:
            try:
                parsed.append(json.loads(value))
            except ValueError:
                parsed.append(value)
        options[name.replace("-", "_")] = parsed or [True]
    return rest, options


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if "--" in argv:
        index = argv.index("--")
        argv, extra = argv[:index], argv[index + 1:]
    cli = parser()
    sim = {}
    if argv[:1] == ["run"]:
        try:
            argv, sim = sim_arguments(argv)
        except ValueError as exc:
            cli.error(str(exc))
    args = cli.parse_args(argv)
    args.sim = sim
    if extra and args.command != "run":
        cli.error("Only run accepts Harbor arguments after --")
    if args.command == "run" and any(arg.split("=", 1)[0] in {"-a", "--agent", "--agent-import-path"}
                                     or arg.startswith("-a") and not arg.startswith("--") for arg in extra):
        cli.error("kinex-eval runs Kinex; Harbor arguments after -- cannot select another agent")
    args.extra = extra
    try:
        result = execute(args)
    except (OSError, ValueError, ImportError, subprocess.SubprocessError) as exc:
        print(f"kinex-eval: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return result.get("returncode", 0) if isinstance(result, dict) else 0
