"""CI outputs deliberately omit prompts, references and model responses."""

from xml.etree import ElementTree as ET

from . import artifacts


def rule_text(rule):
    label = {
        "min_pass": "Pass rate", "min_score": "Mean score", "min_delta": "Pass rate change",
        "max_regressions": "Regressions", "max_unstable": "Unstable cases",
    }[rule["rule"]]
    floor = rule["rule"].startswith("min")
    actual, limit = rule["actual"], rule["limit"]
    if floor:
        actual, limit = f"{actual:.2%}", f"{limit:.2%}"
    if rule["passed"]:
        return f"{label} {actual} {'≥' if floor else '≤'} {limit}"
    relation = "below minimum" if floor else "above maximum"
    return f"{label} · {actual} {relation} {limit}"


def markdown(summary):
    rows = [
        "## EvalBench release review", "",
        "| Variant | Decision | Pass rate | Mean score | Change | Regressions |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    details = []
    for name, run in summary["runs"].items():
        stats = run["overall"]
        item = summary["decisions"].get(name, {})
        diff = item.get("comparison")
        delta = f"{diff['delta'] * 100:+.2f} pp" if diff else "—"
        declines = str(len(diff["regressions"])) if diff else "—"
        status = item.get("status", "baseline").upper()
        rows.append(f"| {name} | {status} | {stats['pass_rate']:.1%} | "
                    f"{stats['mean_score']:.1%} | {delta} | {declines} |")
        if item.get("errors"):
            details.append(f"- **{name}** · Invalid comparison due to provider errors.")
        if diff:
            lo, hi = diff["bootstrap_95"]
            details.append(f"- **{name}** · 95% bootstrap interval "
                           f"[{lo * 100:+.1f}, {hi * 100:+.1f}] pp.")
            if diff["regressions"]:
                details.append("  - Regressions in " + ", ".join(
                    f"`{k}`" for k in diff["regressions"]))
        for rule in item.get("rules", []):
            if not rule["passed"]:
                details.append(f"  - **{rule['tag'] or 'overall'}** · {rule_text(rule)}.")
    return "\n".join([*rows, "", *details, ""])


def junit(summary):
    items = summary["decisions"]
    suite = ET.Element("testsuite", name="EvalBench", tests=str(len(items)),
                       skipped=str(sum(d["status"] == "review" for d in items.values())),
                       failures=str(sum(d["status"] == "blocked" for d in items.values())),
                       errors=str(sum(d["status"] == "error" for d in items.values())))
    for name, item in items.items():
        test = ET.SubElement(suite, "testcase", classname="release", name=name)
        if item["status"] == "review":
            ET.SubElement(test, "skipped", message="No release criteria configured")
        elif item["status"] == "error":
            ET.SubElement(test, "error", message="Provider errors invalidated the comparison")
        elif item["status"] == "blocked":
            reasons = [f"{r['tag'] or 'overall'} · {rule_text(r)}" for r in item["rules"]
                       if not r["passed"]]
            ET.SubElement(test, "failure", message="Release criteria failed").text = "\n".join(reasons)
    return ET.tostring(suite, encoding="unicode") + "\n"


def publish(out, details, runs, decisions):
    from .review import render

    statuses = [d["status"] for d in decisions.values()]
    code = 2 if "error" in statuses else 1 if "blocked" in statuses else 0
    summary = dict(schema=1, plan=details, exit_code=code, decisions=decisions,
                   runs={name: run["summary"] for name, run in runs.items()})
    artifacts.save(out / "decision.json", summary)
    artifacts.write(out / "summary.md", markdown(summary))
    artifacts.write(out / "junit.xml", junit(summary))
    artifacts.write(out / "index.html", render(summary, runs))
    return summary
