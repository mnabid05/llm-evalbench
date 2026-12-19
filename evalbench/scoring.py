"""Pure graders. Every score is in [0, 1]."""

import re
from decimal import Decimal, InvalidOperation, Overflow

from .cases import Case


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
                return float(abs(actual - target) <= limit)
            except (InvalidOperation, Overflow):
                return 0.0
        case _:
            raise ValueError(f"unknown metric {case.metric!r}")
