"""Evaluate explicit release criteria against a matched baseline."""

from math import isclose

from .compare import compare, compatible


FLOORS = {"min_pass": "pass_rate", "min_score": "mean_score", "min_delta": "delta"}
CEILINGS = {"max_regressions": "regressions", "max_unstable": "unstable_cases"}


def validate(gates, slices, tags):
    if not isinstance(slices, dict) or not slices.keys() <= tags:
        raise ValueError("slice rules must use tags in this suite")
    for rules in (gates, *slices.values()):
        if not isinstance(rules, dict) or rules.keys() - FLOORS.keys() - CEILINGS.keys():
            raise ValueError("invalid gate name or rule table")
        for key, limit in rules.items():
            if key in CEILINGS:
                if type(limit) is not int or limit < 0:
                    raise ValueError(f"{key} must be a nonnegative integer")
            else:
                low = -1 if key == "min_delta" else 0
                if type(limit) not in (int, float) or not low <= limit <= 1:
                    raise ValueError(f"{key} must be in [{low}, 1]")


def assess(before, after, gates, slices):
    validate(gates, slices, set(after["summary"]["tags"]))
    errors = [r["summary"]["overall"]["errors"] for r in (before, after)]
    if any(errors):
        compatible(before, after)
        return dict(status="error", comparison=None, rules=[],
                    errors={"baseline": errors[0], "candidate": errors[1]})
    diff = compare(before, after)
    results = []
    for tag, rules in [(None, gates), *slices.items()]:
        stats = after["summary"]["tags"][tag] if tag else after["summary"]["overall"]
        changes = diff["tags"][tag] if tag else diff
        values = dict(stats, regressions=len(changes["regressions"]), delta=changes["delta"])
        for name, limit in rules.items():
            actual = values[(FLOORS | CEILINGS)[name]]
            if name in FLOORS:
                passed = actual >= limit or isclose(actual, limit, rel_tol=0, abs_tol=1e-12)
            else:
                passed = actual <= limit
            results.append(dict(tag=tag, rule=name, actual=actual, limit=limit, passed=passed))
    status = "pass" if all(r["passed"] for r in results) else "blocked"
    return dict(status=status if results else "review", comparison=diff, rules=results)
