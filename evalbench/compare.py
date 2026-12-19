"""Pair runs by case. Trial numbers do not imply matched random seeds."""

from collections import defaultdict
from random import Random
from statistics import fmean


def _rates(run, field="passed"):
    groups = defaultdict(list)
    for row in run["results"]:
        groups[row["id"]].append(row[field])
    return {key: fmean(group) for key, group in groups.items()}


def interval(changes, draws=2000):
    """Percentile bootstrap on case-level changes, preserving repeated trials."""
    rng = Random(42)
    values = list(changes.values())
    means = sorted(fmean(rng.choices(values, k=len(values))) for _ in range(draws))
    return [means[int(draws * 0.025)], means[int(draws * 0.975) - 1]]


def _definitions(run):
    return {r["id"]: (r["metric"], r["threshold"], r["tags"]) for r in run["results"]}


def compatible(before, after):
    if before["suite"] != after["suite"] or before["version"] != after["version"]:
        raise ValueError("suite or evaluator changed, rerun both sides")
    if _definitions(before) != _definitions(after):
        raise ValueError("case ids and grading metadata must match")
    if before["config"]["repeats"] != after["config"]["repeats"]:
        raise ValueError("case ids and repeat counts must match")


def compare(before, after):
    compatible(before, after)
    a, b = _rates(before), _rates(after)
    if before["summary"]["overall"]["errors"] or after["summary"]["overall"]["errors"]:
        raise ValueError("resolve provider errors before comparing runs")
    changes = {key: b[key] - a[key] for key in sorted(a)}
    old_scores, new_scores = _rates(before, "score"), _rates(after, "score")
    scores = {k: new_scores[k] - old_scores[k] for k in changes}
    tags = defaultdict(set)
    for row in after["results"]:
        for tag in row["tags"]:
            tags[tag].add(row["id"])
    slices = {}
    for tag, ids in sorted(tags.items()):
        slices[tag] = {
            "cases": len(ids),
            "delta": fmean(changes[k] for k in sorted(ids)),
            "regressions": [k for k in sorted(ids) if changes[k] < 0],
            "improvements": [k for k in sorted(ids) if changes[k] > 0],
        }
    return {
        "score_changes": scores,
        "score_delta": fmean(scores.values()),
        "tags": slices,
        "bootstrap_95": interval(changes),
        "delta": fmean(changes.values()),
        "regressions": [k for k, d in changes.items() if d < 0],
        "improvements": [k for k, d in changes.items() if d > 0],
        "changes": changes,
    }
