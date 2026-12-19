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
