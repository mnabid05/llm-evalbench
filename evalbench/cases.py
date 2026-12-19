"""Input primitives shared by the suite loader and scorers."""

import json
import math
from dataclasses import dataclass


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _finite(raw):
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError("non-finite number")
    return value


def decode(raw: str):
    try:
        value = json.loads(raw, object_pairs_hook=_unique, parse_float=_finite,
                           parse_constant=_finite)
        json.dumps(value, ensure_ascii=False).encode("utf-8")
        return value
    except RecursionError as exc:
        raise ValueError("excessive JSON nesting") from exc


@dataclass(frozen=True)
class Case:
    id: str
    prompt: str
    expected: object
    metric: str = "exact"
    tags: tuple[str, ...] = ()
    threshold: float = 1.0
    tolerance: float = 0.0
