"""Pair runs by case. Trial numbers do not imply matched random seeds."""

from random import Random
from collections import defaultdict
from statistics import fmean


def _rates(run):
    groups = defaultdict(list)
    for row in run["results"]:
        groups[row["id"]].append(row["passed"])
    return {key: fmean(group) for key, group in groups.items()}


def interval(changes, draws=2000):
    """Percentile bootstrap on case-level changes, preserving repeated trials."""
    rng = Random(42)
    values = list(changes.values())
    means = sorted(fmean(rng.choices(values, k=len(values))) for _ in range(draws))
    return [means[int(draws * 0.025)], means[int(draws * 0.975) - 1]]


def compare(before, after):
    if before["suite"] != after["suite"] or before["version"] != after["version"]:
        raise ValueError("suite or evaluator changed, rerun both sides")
    a, b = _rates(before), _rates(after)
    if a.keys() != b.keys() or before["config"]["repeats"] != after["config"]["repeats"]:
        raise ValueError("case ids and repeat counts must match")
    if before["summary"]["overall"]["errors"] or after["summary"]["overall"]["errors"]:
        raise ValueError("resolve provider errors before comparing runs")
    changes = {key: b[key] - a[key] for key in sorted(a)}
    return {
        "bootstrap_95": interval(changes),
        "delta": fmean(changes.values()),
        "regressions": [k for k, d in changes.items() if d < 0],
        "improvements": [k for k, d in changes.items() if d > 0],
        "changes": changes,
    }
