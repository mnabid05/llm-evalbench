"""Offline release review. Model content is always escaped, never executed."""

import base64
import hashlib
import json
from collections import defaultdict
from html import escape
from importlib.resources import files
from statistics import fmean

from .exports import rule_text


def _asset(name):
    return files("evalbench").joinpath("assets").joinpath(name).read_text(encoding="utf-8")


def _value(value):
    text = json.dumps(value, ensure_ascii=False, indent=2)
    return f"<pre>{escape(text)}</pre>"


def _card(name, stats, decision, run):
    status = decision.get("status", "baseline")
    if status == "pass" and not decision.get("rules"):
        status = "review"
    diff = decision.get("comparison")
    if diff:
        lo, hi = diff["bootstrap_95"]
        delta = f"{diff['delta'] * 100:+.1f} pp"
        note = (f"95% interval [{lo * 100:+.1f}, {hi * 100:+.1f}] pp · "
                f"{len(diff['improvements'])} improved · {len(diff['regressions'])} regressed")
    elif status == "error":
        delta, note = "—", "Provider errors prevent comparison"
    else:
        delta, note = "", "Reference for all changes"
    rules = []
    for rule in sorted(decision.get("rules", []), key=lambda r: r["passed"]):
        css = "pass" if rule["passed"] else "blocked"
        icon = "✓" if rule["passed"] else "×"
        rules.append(f'<li class="{css}">{icon} {escape(rule["tag"] or "Overall")} · '
                     f'{escape(rule_text(rule))}</li>')
    source = run["config"].get("source", "recorded")
    latency = stats["p95_ms"]
    usage = ""
    if source == "chat" and latency is not None:
        usage = f" · p95 {latency:.0f} ms"
        if stats["usage_trials"]:
            tokens = stats["input_tokens"] + stats["output_tokens"]
            usage += f" · {tokens:,} tokens ({stats['usage_trials']}/{stats['trials']} trials)"
    model = run["config"].get("model") or run["config"].get("file") or source
    return f"""<article class="card {status}">
    <div class="row"><h2>{escape(name)}</h2><b class="pill">{status}</b></div>
    <small>{escape(model)}{usage}</small>
    <div class="rate">{stats['pass_rate']:.1%} <span>{delta}</span></div>
    <progress aria-label="Pass rate" max="1" value="{stats['pass_rate']}"></progress>
    <p>{stats['passed']}/{stats['trials']} passed · {stats['mean_score']:.1%} mean score
    · {stats['errors']} errors</p><small>{note}</small><ul>{''.join(rules)}</ul></article>"""


def _slices(summary):
    names = list(summary["runs"])
    base = summary["runs"][names[0]]["tags"]
    if not base:
        return ""
    columns = "".join(f'<th scope="col">{escape(name)}</th>' for name in names)
    rows = []
    for tag, original in sorted(base.items()):
        cells = []
        for name in names:
            stats = summary["runs"][name]["tags"][tag]
            diff = summary["decisions"].get(name, {}).get("comparison")
            delta = diff["tags"][tag]["delta"] if diff else 0
            css = "pass" if delta > 0 else "blocked" if delta < 0 else ""
            change = f' <span class="{css}">{delta * 100:+.1f} pp</span>' if delta else ""
            cells.append(f'<td>{stats["pass_rate"]:.1%}{change}</td>')
        rows.append(f'<tr><th scope="row">{escape(tag)}</th><td>{original["cases"]}</td>'
                    f'{"".join(cells)}</tr>')
    return f"""<details class="slices"><summary>Pass rate by tag · {len(base)} slices</summary>
    <div class="scroll"><table><thead><tr><th>Tag</th><th>Cases</th>{columns}</tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div></details>"""


def _answers(name, trials):
    items = []
    for trial in trials:
        state = "error" if trial["error"] else "pass" if trial["passed"] else "fail"
        if trial["error"]:
            body = _value(trial["error"])
        elif "output" in trial:
            body = _value(trial["output"])
        else:
            body = "<p>Answer omitted</p>"
        checks = []
        for check in trial.get("checks", []):
            label = escape(check["name"])
            mark = "✓" if check["passed"] else "×"
            reason = escape(check["reason"] or "passed")
            checks.append(f'<li>{mark} {label} · {reason}</li>')
        items.append(f'<small class="{state}">Trial {trial["trial"]} · {state} · '
                     f'{trial["score"]:.1%} score</small>{body}<ul>{"".join(checks)}</ul>')
    return f'<section><h4>{escape(name)}</h4>{"".join(items)}</section>'


def _case(key, grouped, decisions):
    first = next(iter(grouped.values()))[0]
    labels = set()
    rates = []
    for name, rows in grouped.items():
        frac = fmean(r["passed"] for r in rows)
        delta = decisions.get(name, {}).get("comparison")
        if delta and delta["changes"][key]:
            labels.add("regressed" if delta["changes"][key] < 0 else "improved")
        if delta and delta["score_changes"][key] < 0:
            labels.add("score-down")
        if any(r["error"] for r in rows):
            labels.add("error")
        if 0 < frac < 1:
            labels.add("unstable")
        if frac < 1:
            labels.add("failed")
        css = "pass" if frac == 1 else "fail"
        rates.append(f'<span class="{css}"><small>{escape(name)}</small> {frac:.0%}</span>')
    order = ["error", "regressed", "unstable", "score-down", "improved", "failed", "stable"]
    state = next((s for s in order if s in labels), "stable")
    context = ""
    if "prompt" in first:
        context = (f'<h4>User prompt</h4>{_value(first["prompt"])}'
                   f'<h4>Reference</h4>{_value(first["expected"])}')
    body = "".join(_answers(n, rows) for n, rows in grouped.items())
    tags = escape(" ".join(first["tags"]))
    flags = " ".join(sorted(labels))
    return order.index(state), f"""<details class="case" data-id="{escape(key)}"
    data-flags="{flags}" data-tags="{tags}">
    <summary><span class="mark {state}">{state}</span>
    <span class="name"><strong>{escape(key)}</strong><small>{tags}</small></span>
    <span class="rates">{''.join(rates)}</span></summary>
    <div class="evidence"><small>{escape(first['metric'])} · pass at {first['threshold']:.1%}</small>
    {context}<div class="answers">{body}</div></div></details>"""


def render(summary, runs):
    css, script = _asset("review.css"), _asset("review.js")
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    cards, grouped, tags = [], defaultdict(dict), set()
    for name, run in runs.items():
        stats = run["summary"]["overall"]
        cards.append(_card(name, stats, summary["decisions"].get(name, {}), run))
        for trial in sorted(run["results"], key=lambda r: r["trial"]):
            grouped[trial["id"]].setdefault(name, []).append(trial)
            tags.update(trial["tags"])
    cases = sorted((_case(k, vs, summary["decisions"]) for k, vs in grouped.items()),
                   key=lambda item: item[0])
    options = "".join(f"<option>{escape(t)}</option>" for t in sorted(tags))
    statuses = [d["status"] for d in summary["decisions"].values()]
    total = len(statuses)
    title = f"{statuses.count('pass')} of {total} candidates passed"
    if total == 1:
        title = {"pass": "Candidate passed", "blocked": "Candidate blocked",
                 "error": "Comparison unavailable"}[statuses[0]]
    if not any(d["rules"] for d in summary["decisions"].values()) and "error" not in statuses:
        title = "Comparison only · no release rules"
    source = "Offline replay" if all(r["config"].get("source") == "replay"
                                    for r in runs.values()) else "Recorded runs"
    suite = escape(summary["plan"]["suite"][:12])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Release review · EvalBench</title><style>{css}</style></head>
<body><main><header class="row"><strong>▥ &nbsp; EvalBench</strong><code>{source} / {suite}</code></header>
<p class="eyebrow">RELEASE REVIEW &nbsp; / &nbsp; {len(grouped)} CASES</p><h1>{title}</h1>
<p>Changes in pass rate use percentage points (pp). Intervals resample whole cases.</p>
<div class="cards">{''.join(cards)}</div>{_slices(summary)}
<div class="row"><h2>Case review</h2><output aria-live="polite">{len(grouped)} cases</output></div>
<div class="tools" hidden><input type="search" aria-label="Search case IDs" placeholder="Find case ID">
<select aria-label="Outcome"><option value="">All outcomes</option>
<option value="regressed">Regressions</option><option value="score-down">Lower scores</option>
<option value="improved">Improvements</option><option value="unstable">Unstable</option>
<option value="failed">Any failure</option><option value="error">Provider errors</option></select>
<select aria-label="Tag"><option value="">All tags</option>{options}</select>
<button type="button" id="reset">Reset</button><button type="button" id="expand">Expand all</button></div>
<div id="cases">{''.join(item[1] for item in cases)}</div>
<p id="empty" hidden>No matching cases. Try another tag or reset the filters.</p>
<footer>EvalBench · Per-case percentages show passing trials. A case can improve in one
candidate and regress in another. Both filters include it.</footer>
</main><script>{script}</script></body></html>"""
