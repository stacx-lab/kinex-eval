"""Prepare, run and report robotics benchmarks with RoboEnv or RoboBridge."""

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
    sim = commands.add_parser("prepare-sim", help="Build the shared simulator base explicitly")
    sim.add_argument("family")
    sim.add_argument("--roboenv", type=Path, default=Path("../RoboEnv"))
    sim.add_argument("--robobridge", type=Path, default=Path("../robobridge"))
    sim.add_argument("--rosbridge", type=Path, default=Path("../rosbridge"))
    sim.add_argument("--provider", choices=("rosbridge",))
    sim.add_argument("--out", type=Path, help="Default: .local/simulators/BACKEND")
    sim.add_argument("--config", type=Path)
    sim_clean = commands.add_parser("clean-sim", help="Remove the simulator base; preserve third_party")
    sim_clean.add_argument("family")
    sim_clean.add_argument("--dry-run", action="store_true")
    prep = commands.add_parser("prepare", help="Build task images using an existing simulator base")
    prep.add_argument("family")
    prep.add_argument("--roboenv", type=Path, default=Path("../RoboEnv"),
                      help="Initial source for third_party/RoboEnv; populated staging is reused")
    prep.add_argument("--robobridge", type=Path, default=Path("../robobridge"))
    prep.add_argument("--rosbridge", type=Path, default=Path("../rosbridge"))
    prep.add_argument("--provider", choices=("rosbridge",))
    prep.add_argument("--kinex", type=Path, default=Path("../kinex"),
                      help="With --variant: source to freeze; otherwise initial companion source")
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
    generation.add_argument("--prepared", type=Path, required=True)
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
    return root


def execute(args):
    if args.command == "doctor":
        versions = {}
        for package in ("rlebench2", "roboenv", "robobridge", "harbor"):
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
        return run(taskset, agent=args.agent, model=args.model,
                   agent_config=args.agent_config, endpoint=args.endpoint,
                   reasoning_effort=args.reasoning_effort, service_tier=args.service_tier,
                   gpu=args.gpu or "0", devices=args.device, concurrency=args.jobs, jobs=args.jobs_dir,
                   name=args.name or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"),
                   identifiers=args.ids, dry_run=args.dry_run, extra=getattr(args, "extra", ()))
    if args.command == "summarize":
        from .report import summarize

        return summarize(args.jobs, args.out)
    root = family_loader.repository(args.repo)
    if args.command == "list" and not args.family:
        return {"families": sorted(p.parent.name for p in (root / "tasks").glob("*/manifest.yaml"))}
    family = family_loader.load(root, args.family)
    if args.command == "prepare-sim":
        from .prepare import prepare_simulator

        provider = family.configuration(args.config).with_provider(args.provider).provider
        source = {"rosbridge": args.rosbridge, "robobridge": args.robobridge, "roboenv": args.roboenv}[provider]
        project = source if source.is_absolute() else root / source
        return prepare_simulator(root, family, project, args.out, config=args.config, provider=args.provider)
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
        config = family.configuration()
        from .roboenv import catalog

        if args.source:
            family.validate_tasks(args.source)
        return {**config.as_dict(), "tasks": [t["id"] for t, _ in catalog(family.task_source(), config)]}
    if args.command == "prepare":
        from .prepare import prepare

        provider = family.configuration(args.config).with_provider(args.provider).provider
        source = {"rosbridge": args.rosbridge, "robobridge": args.robobridge, "roboenv": args.roboenv}[provider]
        project = source if source.is_absolute() else root / source
        kinex = args.kinex if args.kinex.is_absolute() else root / args.kinex
        return prepare(root, family, project, kinex, args.out,
                       config=args.config, identifiers=args.ids, simulator=args.simulator,
                       variant=args.variant, kinex_ref=args.kinex_ref, provider=args.provider,
                       extension_wheel=args.extension_wheel)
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
        if prepared.get("provider") != "rosbridge":
            family.validate_tasks(prepared["source"])
        result = generate_tasks(root, family, prepared, benchmark.with_provider(prepared.get("provider")),
                                identifiers=args.ids)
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
    print(json.dumps(result, indent=2))
    return result.get("returncode", 0) if isinstance(result, dict) else 0
