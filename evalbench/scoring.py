"""Pure graders. Every score is in [0, 1]."""

from .cases import Case


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def score(case: Case, output: str) -> float:
    match case.metric:
        case "exact":
            return float(output == case.expected)
        case "normalized":
            return float(normalize(output) == normalize(case.expected))
        case _:
            raise ValueError(f"unknown metric {case.metric!r}")
