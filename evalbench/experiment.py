"""Plan a baseline and challengers before dispatching any inference."""

import hashlib
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__, artifacts, exports, policy
from .cases import Case
from .chat import Chat
from .providers import Provider, replay_bytes, retry
from .runner import evaluate
from .suite import fingerprint, load


@dataclass
class Variant:
    name: str
    config: dict
    provider: Provider | None
    completed: dict = field(default_factory=dict)


@dataclass
class Plan:
    cases: list[Case]
    variants: list[Variant]
    gates: dict
    slices: dict
    digest: str

    def describe(self):
        counts = {}
        for variant in self.variants:
            config = variant.config
            n = len(self.cases) * config["repeats"]
            remaining = n - len(variant.completed)
            calls = remaining * (1 + config.get("retries", 0)) if config["source"] == "chat" else 0
            counts[variant.name] = dict(source=config["source"], trials=n, reused=len(variant.completed),
                                        max_requests=calls)
        return dict(baseline=self.variants[0].name, cases=len(self.cases),
                    suite=fingerprint(self.cases), plan_sha256=self.digest,
                    variants=counts, max_requests=sum(c["max_requests"] for c in counts.values()))


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"expected nonempty text for {label}")
    return value


def _options(data, allowed, label):
    if not isinstance(data, dict) or data.keys() - allowed:
        raise ValueError(f"invalid {label} settings, allowed fields are {sorted(allowed)}")


def prepare(path: Path, *, endpoint=None, key_env=None, capture=False, resume_from=None):
    raw = path.read_bytes()
    data = tomllib.loads(raw.decode("utf-8"))
    _options(data, {"suite", "baseline", "repeats", "workers", "retries", "timeout",
                    "variants", "gates", "slices"}, "experiment")

    def source(filename):
        return path.parent / _text(filename, "input path")

    cases = load(source(data.get("suite")))
    gates, slices = data.get("gates", {}), data.get("slices", {})
    policy.validate(gates, slices, {t for case in cases for t in case.tags})
    specs = data.get("variants")
    baseline = _text(data.get("baseline"), "baseline")
    if not isinstance(specs, dict) or len(specs) < 2 or baseline not in specs:
        raise ValueError("declare the baseline and at least one challenger in variants")
    settings = {}
    for field, default, low, high in (("repeats", 1, 1, 100), ("workers", 1, 1, 32),
                                      ("retries", 0, 0, 5), ("timeout", 30, 1, 600)):
        value = data.get(field, default)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{field} must be an integer in [{low}, {high}]")
        settings[field] = value
    key = os.getenv(key_env) if key_env else None
    if key_env and (not endpoint or not key):
        raise ValueError("--key-env needs a live endpoint and a populated variable")
    variants = []
    for name in [baseline, *(k for k in specs if k != baseline)]:
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", name):
            raise ValueError("variant names must be short lowercase labels beginning with a letter")
        spec = specs[name]
        _options(spec, {"model", "system", "replay"}, "variant")
        config = dict(name=name, repeats=settings["repeats"], workers=settings["workers"],
                      capture=capture)
        if "replay" in spec:
            if len(spec) != 1:
                raise ValueError("a replay cannot also specify live model options")
            filename = source(spec["replay"])
            content = filename.read_bytes()
            provider = replay_bytes(content, cases, settings["repeats"])
            config.update(source="replay", file=filename.name,
                          replay_sha256=hashlib.sha256(content).hexdigest())
        else:
            model = _text(spec.get("model"), "model")
            system = _text(spec["system"], "system") if "system" in spec else ""
            config.update(source="chat", model=model, retries=settings["retries"],
                          timeout=settings["timeout"],
                          system_sha256=hashlib.sha256(system.encode()).hexdigest())
            provider = None
            if endpoint:
                chat = Chat(endpoint, model, key=key, system=system, timeout=settings["timeout"])
                provider = retry(chat, settings["retries"])
                config["endpoint_sha256"] = hashlib.sha256(endpoint.encode()).hexdigest()
        variants.append(Variant(name, config, provider))
    if endpoint and all(v.config["source"] == "replay" for v in variants):
        raise ValueError("endpoint supplied for an offline experiment")
    plan = Plan(cases, variants, gates, slices, hashlib.sha256(raw).hexdigest())
    if resume_from is not None:
        _reuse(plan, resume_from)
    return plan


def _reuse(plan, directory):
    """Only reuse successful generations. A wrong answer is still a completed trial."""
    suite = fingerprint(plan.cases)
    by_id = {case.id: case for case in plan.cases}
    found = False
    for variant in plan.variants:
        path = directory / f"run-{variant.name}.json"
        if not path.is_file():
            continue
        found = True
        previous = artifacts.read(path)
        if (previous["version"] != __version__ or previous["suite"] != suite
                or previous["config"] != variant.config):
            raise ValueError(f"incompatible saved run for {variant.name}, check inputs and options")
        if set(previous["ids"]) != {c.id for c in plan.cases}:
            raise ValueError("saved case IDs do not match")
        for row in previous["results"]:
            case = by_id[row["id"]]
            if (row["metric"] != case.metric or row["threshold"] != case.threshold
                    or row["tags"] != list(case.tags) or row.get("prompt", case.prompt) != case.prompt):
                raise ValueError("saved trial metadata does not match suite")
            if row["error"] is None:
                variant.completed[row["id"], row["trial"]] = row
    if not found:
        raise ValueError("no matching saved variant runs")


def execute(plan: Plan, out: Path, max_requests=None):
    details = plan.describe()
    if max_requests is not None and details["max_requests"] > max_requests:
        raise ValueError(f"plan exceeds the cap of {max_requests} requests including retries")
    if any(v.provider is None for v in plan.variants):
        raise ValueError("live variants need --endpoint, use --plan to preview without sending")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError("choose a new or empty output directory")
    out.mkdir(parents=True, exist_ok=True)
    runs, decisions = {}, {}
    for variant in plan.variants:
        cfg = variant.config
        rows = evaluate(plan.cases, variant.provider, repeats=cfg["repeats"],
                        workers=cfg["workers"], capture=cfg["capture"],
                        completed=variant.completed)
        run = artifacts.build(plan.cases, rows, cfg)
        artifacts.save(out / f"run-{variant.name}.json", run)
        runs[variant.name] = run
        if variant.name != details["baseline"]:
            decisions[variant.name] = policy.assess(
                runs[details["baseline"]], run, plan.gates, plan.slices
            )
    return exports.publish(out, details, runs, decisions), runs
