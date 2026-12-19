"""Pure graders. Every score is in [0, 1]."""

import json
import re
from collections import Counter
from decimal import Decimal, InvalidOperation, Overflow, localcontext

from .cases import Case, decode


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def score(case: Case, output: str) -> float:
    match case.metric:
        case "exact":
            return float(output == case.expected)
        case "normalized":
            return float(normalize(output) == normalize(case.expected))
        case "contains" | "excludes":
            present = normalize(case.expected) in normalize(output)
            return float(present == (case.metric == "contains"))
        case "max_words":
            return float(len(output.split()) <= case.expected)
        case "rubric":
            return grade(case, output)[0]
        case "numeric":
            raw = output.strip()
            if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", raw):
                return 0.0
            try:
                actual, target = Decimal(raw), Decimal(str(case.expected))
                limit = Decimal(str(case.tolerance))
                if not limit:
                    return float(actual == target)
                # Build exact bounds from the finite JSON inputs. Avoid rounding
                # a very long model response into the acceptance interval.
                with localcontext() as ctx:
                    ctx.prec = 700
                    return float(target - limit <= actual <= target + limit)
            except (InvalidOperation, Overflow):
                return 0.0
        case "json":
            try:
                parsed = decode(output)
                return float(json.dumps(parsed, sort_keys=True)
                             == json.dumps(case.expected, sort_keys=True))
            except (ValueError, RecursionError):
                return 0.0
        case "token_f1":
            actual = Counter(normalize(output).split())
            target = Counter(normalize(case.expected).split())
            total = actual.total() + target.total()
            return 2 * (actual & target).total() / total if total else 1.0
        case _:
            raise ValueError(f"unknown metric {case.metric!r}")


def _field(root, path, metric):
    value = root
    for key in path:
        if isinstance(value, dict) and isinstance(key, str):
            value = value[key]
        elif isinstance(value, list) and type(key) is int:
            value = value[key]
        else:
            raise TypeError()
    if metric == "json" or (metric == "numeric" and type(value) in (int, float)):
        return json.dumps(value)
    if not isinstance(value, str) or metric == "numeric":
        raise TypeError()
    return value


def grade(case: Case, output: str):
    """Return the score and non-sensitive diagnostics for each rubric check."""
    if case.metric != "rubric":
        return score(case, output), []
    invalid = object()
    root = invalid
    if any("path" in check for check in case.expected):
        try:
            root = decode(output)
        except ValueError:
            pass
    checks = []
    for spec in case.expected:
        rule = Case(case.id, case.prompt, spec["expected"], spec["metric"],
                    threshold=spec.get("threshold", 1), tolerance=spec.get("tolerance", 0))
        try:
            text = output if "path" not in spec else _field(root, spec["path"], rule.metric)
            value = score(rule, text)
            reason = None if value >= rule.threshold else "below threshold"
        except (KeyError, TypeError, IndexError):
            value = 0.0
            reason = "invalid JSON" if root is invalid else "missing field or wrong type"
        checks.append(dict(name=spec["name"], metric=rule.metric, score=value,
                           passed=reason is None, reason=reason))
    return sum(c["passed"] for c in checks) / len(checks), checks
