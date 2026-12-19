"""Command-line interface. Network access requires an explicit endpoint."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from . import __version__, artifacts, experiment, exports, policy
from .chat import Chat
from .focus import subset
from .providers import replay_bytes, retry
from .report import render
from .runner import evaluate
from .suite import fingerprint, load


def fraction(raw):
    value = float(raw)
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return value


def parser():
    root = argparse.ArgumentParser(prog="evalbench", description=__doc__)
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="check a JSONL suite")
    run = commands.add_parser("run", help="score replayed or live responses")
    for cmd in (validate, run):
        cmd.add_argument("suite", type=Path)
        cmd.add_argument("--tag", help="select one tag after validation")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--replay", type=Path, help="JSON mapping of ids to outputs")
    source.add_argument("--endpoint", help="full chat completions URL")
    run.add_argument("--model")
    run.add_argument("--system", type=Path, help="UTF-8 system prompt file")
    run.add_argument("--key-env", help="environment variable containing the bearer token")
    run.add_argument("--timeout", type=float, default=30, help="socket timeout in seconds")
    run.add_argument("--retries", type=int, default=0)
    run.add_argument("--workers", type=int, default=1)
    run.add_argument("--repeats", type=int, default=1)
    run.add_argument("--capture", action="store_true", help="store prompts, references and answers")
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--min-pass", type=fraction, default=0)
    run.add_argument("--min-score", type=fraction, default=0)
    diff = commands.add_parser("compare", help="compare two compatible reports")
    diff.add_argument("baseline", type=Path)
    diff.add_argument("candidate", type=Path)
    diff.add_argument("--out", type=Path, help="new directory for a release review")
    diff.add_argument("--max-regressions", type=int, help="allowed number of declining cases")
    html = commands.add_parser("report", help="render a standalone HTML report")
    html.add_argument("run", type=Path)
    html.add_argument("--out", type=Path, required=True)
    regrade = commands.add_parser("rescore", help="grade captured outputs without new requests")
    regrade.add_argument("run", type=Path)
    regrade.add_argument("suite", type=Path)
    regrade.add_argument("--out", type=Path, required=True)
    regrade.add_argument("--capture", action="store_true", help="retain text in the new run")
    exp = commands.add_parser("experiment", help="compare variants from a TOML file")
    exp.add_argument("config", type=Path)
    mode = exp.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="validate inputs and preview call counts")
    mode.add_argument("--out", type=Path, help="new experiment directory")
    exp.add_argument("--resume-from", type=Path, help="reuse completed trials from a prior directory")
    exp.add_argument("--json", action="store_true", help="print the complete decision document")
    exp.add_argument("--endpoint", help="explicit chat endpoint for live variants")
    exp.add_argument("--key-env", help="bearer token environment variable")
    exp.add_argument("--max-requests", type=int, help="cap all live attempts including retries")
    exp.add_argument("--capture", action="store_true", help="keep user prompts, references and answers")
    focus = commands.add_parser("focus", help="export a suite of failing or regressed cases")
    focus.add_argument("suite", type=Path)
    focus.add_argument("candidate", type=Path)
    focus.add_argument("--baseline", type=Path, help="select only case-level regressions")
    focus.add_argument("--tag", help="match the original run selection")
    focus.add_argument("--out", type=Path, required=True)
    return root


def configure(args, cases):
    config = dict(workers=args.workers, repeats=args.repeats, capture=args.capture)
    if args.replay:
        if args.model or args.system or args.key_env or args.retries or args.timeout != 30:
            raise ValueError("live options are incompatible with replay")
        data = args.replay.read_bytes()
        provider = replay_bytes(data, cases, args.repeats)
        config["replay_sha256"] = hashlib.sha256(data).hexdigest()
        config.update(source="replay", file=args.replay.name)
    else:
        if not args.model:
            raise ValueError("--endpoint requires --model")
        key = os.getenv(args.key_env) if args.key_env else None
        if args.key_env and not key:
            raise ValueError("requested credential variable is empty")
        system = args.system.read_text(encoding="utf-8") if args.system else ""
        chat = Chat(args.endpoint, args.model, key=key, system=system, timeout=args.timeout)
        provider = retry(chat, args.retries)
        config.update(source="chat", model=args.model, timeout=args.timeout,
                      retries=args.retries, system_sha256=hashlib.sha256(system.encode()).hexdigest(),
                      endpoint_sha256=hashlib.sha256(args.endpoint.encode()).hexdigest())
    return provider, config


def execute(args):
    if args.command == "focus":
        if args.out.exists() or args.out.is_symlink():
            raise ValueError("choose a new output file for the focused suite")
        cases = load(args.suite, args.tag)
        before = artifacts.read(args.baseline) if args.baseline else None
        text = subset(cases, artifacts.read(args.candidate), before)
        artifacts.write(args.out, text)
        count = len(text.splitlines())
        print(f"Saved {count} {'case' if count == 1 else 'cases'} to {args.out}")
        return 0
    if args.command == "experiment":
        plan = experiment.prepare(args.config, endpoint=args.endpoint, key_env=args.key_env,
                                  capture=args.capture, resume_from=args.resume_from)
        if args.plan:
            print(json.dumps(plan.describe(), indent=2))
            return 0
        summary, _ = experiment.execute(plan, args.out, args.max_requests)
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            print(exports.markdown(summary))
            print(f"Open {args.out / 'index.html'} for the full review.")
        return summary["exit_code"]
    if args.command == "rescore":
        if args.out.resolve() in (args.suite.resolve(), args.run.resolve()):
            raise ValueError("output would overwrite an input")
        report = artifacts.rescore(artifacts.read(args.run), load(args.suite), args.capture)
        artifacts.save(args.out, report)
        print(json.dumps(report["summary"], indent=2))
        return 2 if report["summary"]["overall"]["errors"] else 0
    if args.command == "report":
        if args.run.resolve() == args.out.resolve():
            raise ValueError("output would overwrite the run")
        artifacts.write(args.out, render(artifacts.read(args.run)))
        return 0
    if args.command == "compare":
        before, after = artifacts.read(args.baseline), artifacts.read(args.candidate)
        gates = {} if args.max_regressions is None else {"max_regressions": args.max_regressions}
        decision = policy.assess(before, after, gates, {})
        if args.out:
            args.out.mkdir(parents=True, exist_ok=False)
            exports.publish(args.out, dict(baseline="baseline", suite=before["suite"]),
                            {"baseline": before, "candidate": after}, {"candidate": decision})
        if decision["status"] == "error":
            raise ValueError("resolve provider errors before comparing runs")
        print(json.dumps(decision["comparison"], indent=2))
        if decision["status"] == "blocked":
            print("case regression budget exceeded", file=sys.stderr)
            return 1
        return 0
    cases = load(args.suite, args.tag)
    if args.command == "validate":
        print(f"{len(cases)} cases · {fingerprint(cases)}")
        return 0
    for source in (args.suite, args.replay, args.system):
        if source and args.out.resolve() == source.resolve():
            raise ValueError("output would overwrite an input")
    provider, config = configure(args, cases)
    rows = evaluate(cases, provider, workers=args.workers, repeats=args.repeats,
                    capture=args.capture)
    report = artifacts.build(cases, rows, config)
    artifacts.save(args.out, report)
    print(json.dumps(report["summary"], indent=2))
    overall = report["summary"]["overall"]
    if overall["errors"]:
        return 2
    if overall["pass_rate"] < args.min_pass or overall["mean_score"] < args.min_score:
        print("minimum quality threshold missed", file=sys.stderr)
        return 1
    return 0


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return execute(args)
    except (OSError, ValueError, OverflowError) as exc:
        print(f"evalbench: {exc}", file=sys.stderr)
        return 2
