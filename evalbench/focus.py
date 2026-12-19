"""Reproduce the failing subset of a run from the original suite."""

import json
from dataclasses import asdict

from .compare import compare
from .suite import fingerprint


def subset(cases, candidate, baseline=None):
    if fingerprint(cases) != candidate["suite"]:
        raise ValueError("provide the exact suite and tag used for this run")
    if baseline is not None:
        wanted = set(compare(baseline, candidate)["regressions"])
    else:
        wanted = {row["id"] for row in candidate["results"] if not row["passed"]}
    if not wanted:
        raise ValueError("no matching failures, no suite written")
    lines = []
    for case in cases:
        if case.id not in wanted:
            continue
        raw = asdict(case)
        if case.metric != "numeric":
            del raw["tolerance"]
        lines.append(json.dumps(raw, ensure_ascii=False))
    if len(lines) != len(wanted):
        raise ValueError("result IDs do not match the suite")
    return "\n".join(lines) + "\n"
