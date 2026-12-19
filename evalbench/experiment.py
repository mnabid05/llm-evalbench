"""Plan a baseline and challengers before dispatching any inference."""

import hashlib
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import artifacts, policy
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


@dataclass
class Plan:
    cases: list[Case]
    variants: list[Variant]
    gates: dict
    slices: dict
    inputs: set[Path]
    digest: str

    def describe(self):
        counts = {}
        for variant in self.variants:
            config = variant.config
            n = len(self.cases) * config["repeats"]
            calls = n * (1 + config.get("retries", 0)) if config["source"] == "chat" else 0
            counts[variant.name] = dict(source=config["source"], trials=n, max_requests=calls)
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


def prepare(path: Path, *, endpoint=None, key_env=None, capture=False):
    raw = path.read_bytes()
    data = tomllib.loads(raw.decode("utf-8"))
    _options(data, {"suite", "baseline", "repeats", "workers", "retries", "timeout",
                    "variants", "gates", "slices"}, "experiment")
    inputs = {path.resolve()}

    def source(filename):
        target = path.parent / _text(filename, "input path")
        inputs.add(target.resolve())
        return target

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
    return Plan(cases, variants, gates, slices, inputs, hashlib.sha256(raw).hexdigest())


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
                        workers=cfg["workers"], capture=cfg["capture"])
        run = artifacts.build(plan.cases, rows, cfg)
        artifacts.save(out / f"run-{variant.name}.json", run)
        runs[variant.name] = run
        if variant.name != details["baseline"]:
            decisions[variant.name] = policy.assess(
                runs[details["baseline"]], run, plan.gates, plan.slices
            )
    statuses = [d["status"] for d in decisions.values()]
    code = 2 if "error" in statuses else 1 if "blocked" in statuses else 0
    summary = dict(schema=1, plan=details, exit_code=code, decisions=decisions,
                   runs={name: run["summary"] for name, run in runs.items()})
    artifacts.save(out / "decision.json", summary)
    return summary, runs
