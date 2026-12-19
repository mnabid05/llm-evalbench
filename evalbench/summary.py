"""Trial-weighted statistics with explicit coverage for usage metadata."""

from collections import defaultdict
from math import ceil
from statistics import fmean


def aggregate(rows):
    if not rows:
        raise ValueError("empty results")
    states = defaultdict(set)
    for row in rows:
        states[row["id"]].add(row["passed"])
    elapsed = sorted(r["latency_ms"] for r in rows if r["error"] is None)
    complete = [r for r in rows if r["input_tokens"] is not None
                and r["output_tokens"] is not None]
    passed = sum(r["passed"] for r in rows)
    return {
        "cases": len(states),
        "trials": len(rows),
        "passed": passed,
        "pass_rate": passed / len(rows),
        "mean_score": fmean(r["score"] for r in rows),
        "errors": len(rows) - len(elapsed),
        "unstable_cases": sum(len(v) == 2 for v in states.values()),
        "p95_ms": elapsed[ceil(0.95 * len(elapsed)) - 1] if elapsed else None,
        "usage_trials": len(complete),
        "input_tokens": sum(r["input_tokens"] for r in complete) if complete else None,
        "output_tokens": sum(r["output_tokens"] for r in complete) if complete else None,
    }


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        for tag in row["tags"]:
            groups[tag].append(row)
    return {"overall": aggregate(rows),
            "tags": {tag: aggregate(items) for tag, items in sorted(groups.items())}}
