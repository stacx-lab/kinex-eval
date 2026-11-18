"""Prepare, run and report RoboTwin agent benchmarks on rosbridge."""

import argparse
import importlib.metadata
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import family_loader, providers
from .io import read_json, write_json


class SingleAgent(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error("Specify -a/--agent only once")
        setattr(namespace, self.dest, values)


def parser():
    root = argparse.ArgumentParser(prog="rlebench", description=__doc__)
    root.add_argument("--repo", type=Path)
    commands = root.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list")
    listing.add_argument("family", nargs="?")
    listing.add_argument("--source", type=Path)
    listing.add_argument("--config", type=Path)
    sim = commands.add_parser("prepare-sim", help="Build the shared simulator base explicitly")
    sim.add_argument("family")
    sim.add_argument("--rosbridge", type=Path, default=Path("../rosbridge"))
    sim.add_argument("--provider", choices=("rosbridge",))
    sim.add_argument("--out", type=Path, help="Default: .local/simulators/BACKEND")
    sim.add_argument("--config", type=Path)
    sim_clean = commands.add_parser("clean-sim", help="Remove the simulator base; preserve third_party")
    sim_clean.add_argument("family")
    sim_clean.add_argument("--dry-run", action="store_true")
    prep = commands.add_parser("prepare", help="Build task images using an existing simulator base")
    prep.add_argument("family")
    prep.add_argument("--rosbridge", type=Path, default=Path("../rosbridge"),
                      help="Initial source for third_party/rosbridge; populated staging is reused")
    prep.add_argument("--provider", choices=("rosbridge",))
    prep.add_argument("--kinex", type=Path, default=Path("../kinex"), help="Kinex source to freeze")
    prep.add_argument("--variant", help="Isolate prepared directory, generated tasks, images and source")
    prep.add_argument("--kinex-ref", help="Freeze this Git revision; requires --variant; default freezes workspace")
    prep.add_argument("--out", type=Path, help="Default: .local/prepared/FAMILY")
    prep.add_argument("--config", type=Path)
    prep.add_argument("--ids", nargs="+")
    prep.add_argument("--simulator", type=Path, help="Explicit simulator.json receipt")
    prep.add_argument("--extension-wheel", type=Path,
                      help="Install this frozen runtime-extension wheel in owner and agent images")
    cleaning = commands.add_parser("clean", help="Remove task outputs/images; preserve simulator base and third_party")
    cleaning.add_argument("family")
    cleaning.add_argument("--variant")
    cleaning.add_argument("--dry-run", action="store_true", help="List cleanup targets without removing them")
    generation = commands.add_parser("generate")
    generation.add_argument("family")
    generation.add_argument("--prepared", type=Path,
                            help="Prepared receipt; inferred for the robotwin entry")
    generation.add_argument("--config", type=Path)
    generation.add_argument("--ids", nargs="+")
    run = commands.add_parser("run", epilog="Endpoints: " + "; ".join(
        f"{agent}: {', '.join(endpoints)}" for agent, endpoints in providers.ENDPOINTS.items()))
    run.add_argument("taskset", type=Path, nargs="+", help="Families, task directories, or prepared directories")
    run.add_argument("-a", "--agent", required=True, action=SingleAgent,
                     help="kinex, cc, codex, agy, grok, oracle, or another Harbor name/module:Class")
    run.add_argument("-m", "--model", help="provider/model; optional for oracle")
    run.add_argument("-e", "--endpoint", help="Model endpoint and credentials, e.g. kimi/kimi-code")
    run.add_argument("--agent-config", type=Path)
    run.add_argument("--reasoning-effort", help="Override the agent's reasoning effort")
    run.add_argument("--service-tier", choices=("default", "priority"),
                     help="OpenAI service tier for Codex or Kinex; default disables Codex fast mode")
    placement = run.add_mutually_exclusive_group()
    placement.add_argument("--device", nargs="+", help="cpu | cuda:N [cuda:M ...]; default cuda:0")
    placement.add_argument("--gpu", help="Alias for --device cuda:N")
    run.add_argument("--ids", nargs="+")
    run.add_argument("--jobs", type=int, default=1, help="Concurrent CPU tasks; GPU runs use the device pool")
    run.add_argument("-o", "--jobs-dir", type=Path, default=Path("jobs"))
    run.add_argument("--name", "--job-name", default=None)
    run.add_argument("--dry-run", action="store_true")
    report = commands.add_parser("summarize")
    report.add_argument("jobs", type=Path)
    report.add_argument("--out", type=Path)
    doctor = commands.add_parser("doctor")
    doctor.add_argument("--docker", action="store_true")
    for command in (listing, sim, prep, generation, run, cleaning, sim_clean):
        command.add_argument("--suite", choices=("easy", "hard", "plus"),
                             help="robotwin entry only; default: easy")
        command.add_argument("--instructions", choices=("rle", "native"),
                             help="robotwin entry only; default: rle; --config owns custom instructions")
        command.add_argument("--plus-config", nargs="+", metavar="CONFIG",
                             help="robotwin Plus configurations (demo_clean, demo_language_plus, etc.); default: all")
    for command in (listing, generation, run, cleaning, sim_clean):
        command.add_argument("--provider", choices=("rosbridge",))
    for command in (generation, run):
        command.add_argument("--variant", help="robotwin entry: append an isolated experiment name")
    for command in (run, cleaning, sim_clean):
        command.add_argument("--config", type=Path, help="robotwin entry: custom benchmark manifest")
    return root


def select_robotwin(args, root):
    targets = [str(path) for path in args.taskset] if args.command == "run" else []
    unified = getattr(args, "family", None) == "robotwin" or "robotwin" in targets
    if not unified:
        if any(getattr(args, key, None) is not None for key in ("suite", "instructions", "plus_config")):
            raise ValueError("--suite, --instructions and --plus-config require the robotwin entry")
        if args.command in {"run", "generate"} and any(
                getattr(args, key, None) is not None for key in
                (("variant", "provider", "config") if args.command == "run" else ("variant", "provider"))):
            raise ValueError("These selection options require the robotwin entry")
        if args.command == "clean" and (args.provider is not None or args.config is not None):
            raise ValueError("--provider and --config on clean require the robotwin entry")
        return None
    if targets and targets != ["robotwin"]:
        raise ValueError("Run the robotwin entry separately from other tasksets")
    from .robotwin import resolve

    selection = resolve(root, **{key: getattr(args, key, None) for key in
                        ("suite", "instructions", "plus_config", "provider", "config", "variant")},
                        identifiers=getattr(args, "ids", None))
    args.family, args.config = selection.family, selection.benchmark
    args.provider, args.variant = selection.benchmark.provider, selection.variant
    args.robotwin_selection = selection
    if args.command == "run":
        args.taskset = [Path(root) / "generated" / selection.artifact_family]
    if args.command == "generate" and args.prepared is None:
        args.prepared = Path(selection.describe(root)["prepared"])
    return selection


def execute(args):
    if args.command == "doctor":
        versions = {}
        for package in ("rlebench2", "rosbridge", "harbor"):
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
    if args.command == "summarize":
        from .report import summarize

        return summarize(args.jobs, args.out)
    root = family_loader.repository(args.repo)
    selection = select_robotwin(args, root)
    if args.command == "run":
        from .prepare import resolve_target
        from .runner import run

        taskset = [resolve_target(root, target) for target in args.taskset]
        return run(taskset, agent=args.agent, model=args.model,
                   agent_config=args.agent_config, endpoint=args.endpoint,
                   reasoning_effort=args.reasoning_effort, service_tier=args.service_tier,
                   gpu=args.gpu or "0", devices=args.device, concurrency=args.jobs, jobs=args.jobs_dir,
                   name=args.name or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"),
                   identifiers=args.ids, dry_run=args.dry_run, extra=getattr(args, "extra", ()))
    if args.command == "list" and not args.family:
        return {"families": sorted(p.parent.name for p in (root / "tasks").glob("*/manifest.yaml")),
                "entrypoints": ["robotwin"]}
    family = family_loader.load(root, args.family)
    if args.command == "prepare-sim":
        from .prepare import prepare_simulator

        project = args.rosbridge if args.rosbridge.is_absolute() else root / args.rosbridge
        return prepare_simulator(root, family, project, args.out, config=args.config)
    if args.command == "clean-sim":
        from .artifacts import clean
        from .prepare import simulator_owner

        return clean(root, simulator_owner(family, getattr(args, "config", None)), dry_run=args.dry_run)
    if args.command == "clean":
        from .artifacts import clean

        if args.variant and ("/" in args.variant or ".." in args.variant):
            raise ValueError("Invalid variant")
        return clean(root, f"{args.family}-{args.variant}" if args.variant else args.family,
                     dry_run=args.dry_run)
    if args.command == "list":
        config = family.configuration(args.config)
        from .task_harness.catalog import catalog

        if args.source:
            from .task_harness.ros_runtime import validate_catalog

            validate_catalog(family.task_source(), config, args.source)
        return {**config.as_dict(), "tasks": [t["id"] for t, _ in catalog(family.task_source(), config)]}
    if args.command == "prepare":
        from .prepare import prepare

        project = args.rosbridge if args.rosbridge.is_absolute() else root / args.rosbridge
        kinex = args.kinex if args.kinex.is_absolute() else root / args.kinex
        return prepare(root, family, project, kinex, args.out,
                       config=args.config, identifiers=args.ids, simulator=args.simulator,
                       variant=args.variant, kinex_ref=args.kinex_ref, extension_wheel=args.extension_wheel)
    if args.prepared is None:
        raise ValueError("generate requires --prepared for task family entries")
    prepared = read_json(args.prepared)
    if selection and (prepared.get("artifact_family") != selection.artifact_family
                      or prepared.get("benchmark_config") != selection.benchmark.as_dict()):
        raise ValueError("Prepared RoboTwin preset differs; use matching options or prepare a new preset")
    from .artifacts import operation_lock
    from .prepare import generate_tasks
    from .task_harness.benchmark_config import Benchmark
    from .tasksets import discover

    benchmark = (Benchmark.from_dict(prepared["benchmark_config"])
                 if args.config is None else family.configuration(args.config))
    if benchmark.extension != prepared["benchmark_config"].get("extension"):
        raise ValueError("Runtime extension changed; prepare a new isolated variant")
    with operation_lock(root):
        if prepared.get("provider") != "rosbridge":
            raise ValueError("Prepared receipt is not a rosbridge preparation; rerun rlebench prepare")
        result = generate_tasks(root, family, prepared, benchmark, identifiers=args.ids)
        write_json(args.prepared, {**prepared, **result})
        return {**result, "tasks": discover(result["taskset"])}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if "--" in argv:
        index = argv.index("--")
        argv, extra = argv[:index], argv[index + 1:]
    cli = parser()
    args = cli.parse_args(argv)
    if extra and args.command != "run":
        cli.error("Only run accepts Harbor arguments after --")
    if args.command == "run":
        agent_parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
        agent_parser.add_argument("-a", "--agent", action=SingleAgent)
        agent_parser.parse_known_args(extra, namespace=argparse.Namespace(agent=args.agent))
        if any(arg == "--agent-import-path" or arg.startswith("--agent-import-path=") for arg in extra):
            cli.error("Specify the agent once with -a before --")
    args.extra = extra
    try:
        result = execute(args)
    except (OSError, ValueError, ImportError, subprocess.SubprocessError) as exc:
        print(f"rlebench: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "robotwin_selection", None) and isinstance(result, dict):
        result["robotwin"] = args.robotwin_selection.describe(family_loader.repository(args.repo))
    print(json.dumps(result, indent=2))
    return result.get("returncode", 0) if isinstance(result, dict) else 0
