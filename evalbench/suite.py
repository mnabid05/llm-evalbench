"""Validate a complete suite before starting any requests."""

import hashlib
import json
import math
import re
from dataclasses import asdict
from pathlib import Path

from .cases import Case, decode


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _label(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][\w.-]*", value)


def parse(data) -> Case:
    if not isinstance(data, dict):
        raise ValueError("expected an object")
    try:
        case = Case(**data)
    except TypeError as exc:
        raise ValueError(str(exc)) from exc
    if not _label(case.id) or not isinstance(case.prompt, str) or not case.prompt.strip():
        raise ValueError("invalid id or empty prompt")
    if not isinstance(case.tags, (list, tuple)) or not all(map(_label, case.tags)):
        raise ValueError("tags must be an array of labels")
    if len(set(case.tags)) != len(case.tags):
        raise ValueError("duplicate tag")
    if not _number(case.threshold) or not 0 < case.threshold <= 1:
        raise ValueError("threshold must be in (0, 1]")
    if not _number(case.tolerance) or case.tolerance < 0:
        raise ValueError("tolerance must be nonnegative")
    if case.metric == "numeric":
        if not _number(case.expected):
            raise ValueError("numeric reference required")
    elif "tolerance" in data:
        raise ValueError("tolerance only applies to numeric")
    elif case.metric in ("exact", "normalized", "token_f1"):
        if not isinstance(case.expected, str):
            raise ValueError("string reference required")
    elif case.metric in ("contains", "excludes"):
        if not isinstance(case.expected, str) or not case.expected.strip():
            raise ValueError("nonempty text required")
    elif case.metric == "max_words":
        if type(case.expected) is not int or case.expected < 0:
            raise ValueError("max_words requires a nonnegative integer")
    elif case.metric == "rubric":
        _validate_checks(case.expected)
    elif case.metric != "json":
        raise ValueError("unknown metric")
    return Case(**{**data, "tags": tuple(case.tags)})


def _validate_checks(checks):
    if not isinstance(checks, list) or not checks:
        raise ValueError("rubric requires a nonempty list of checks")
    names = set()
    for item in checks:
        if not isinstance(item, dict) or item.keys() - {
            "name", "metric", "expected", "path", "threshold", "tolerance"
        }:
            raise ValueError("invalid rubric check fields")
        name = item.get("name")
        if not _label(name) or name in names:
            raise ValueError("check names must be unique labels")
        names.add(name)
        metric = item.get("metric")
        if not metric or metric == "rubric":
            raise ValueError(f"{name} needs a non-rubric metric")
        if "path" in item:
            path = item["path"]
            if not isinstance(path, list) or not all(
                isinstance(k, str) or (type(k) is int and k >= 0) for k in path
            ):
                raise ValueError(f"{name} needs an array of keys or indices")
        parse(dict(id=name, prompt="check", **{
            k: v for k, v in item.items() if k not in ("name", "path")
        }))


def load(path: Path, tag: str | None = None) -> list[Case]:
    seen, cases = set(), []
    with path.open(encoding="utf-8") as stream:
        for line, raw in enumerate(stream, 1):
            if not raw.strip():
                continue
            try:
                case = parse(decode(raw))
                if case.id in seen:
                    raise ValueError(f"duplicate id {case.id}")
            except (ValueError, OverflowError) as exc:
                raise ValueError(f"{path}:{line}: {exc}") from exc
            seen.add(case.id)
            if tag is None or tag in case.tags:
                cases.append(case)
    if not cases:
        raise ValueError("no matching cases")
    return cases


def fingerprint(cases: list[Case]) -> str:
    records = [asdict(case) for case in sorted(cases, key=lambda c: c.id)]
    return hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()
