"""Portable HTML with no scripts, external assets or network dependencies."""

import json
from html import escape


STYLE = """
*{box-sizing:border-box}body{background:#f5f6f8;color:#182538;margin:0;
font:16px/1.55 system-ui,sans-serif}main{max-width:980px;padding:32px 5%;margin:auto}
header,summary,.line{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
header{border-bottom:1px solid #c8d0db;padding-bottom:14px;justify-content:space-between}
h1{font-size:clamp(34px,6vw,60px);margin:22px 0 0;letter-spacing:-.05em}
h2{margin:30px 0 10px;font-size:21px}small,p{color:#495d73}
strong,code{overflow-wrap:anywhere}header strong{letter-spacing:.12em}
.line{gap:24px}table,details{background:white;border:1px solid #dce1e8;border-radius:10px}
table{width:100%;border-spacing:0}td,th{text-align:right;padding:10px;border-bottom:1px solid #eee}
th:first-child{text-align:left;overflow-wrap:anywhere}
details{margin:8px 0;padding:14px 18px}summary{cursor:pointer}
summary strong{flex:1}summary:after{content:"+"}details[open] summary:after{content:"−"}
b{color:#116650}.bad{color:#ab311b}pre{white-space:pre-wrap;overflow-wrap:anywhere;
background:#f3f5fa;padding:12px;margin:4px 0 12px}meter{accent-color:#116650;width:100%}
@media(max-width:540px){td,th{padding:6px;font-size:13px}.line{gap:9px}}
"""


def _case(row):
    status = "ERROR" if row["error"] else "PASS" if row["passed"] else "FAIL"
    color = "" if row["passed"] else "bad"
    fields = []
    for key in ("prompt", "expected", "output", "error"):
        if key not in row or (key == "error" and not row[key]):
            continue
        value = json.dumps(row[key], ensure_ascii=False, indent=2)
        fields.append(f"<small>{key.title()}</small><pre>{escape(value)}</pre>")
    for check in row.get("checks", []):
        verdict = "PASS" if check["passed"] else "FAIL"
        reason = check["reason"] or "passed"
        fields.append(f'<p>{verdict} · {escape(check["name"])} · {escape(reason)}</p>')
    return f"""<details><summary><b class="{color}">{status}</b>
        <strong>{escape(row['id'])} · {row['trial']}</strong>
        <small>{escape(row['metric'])}</small> {row['score']:.1%}</summary>
        <p>Pass at {row['threshold']:.1%} · {row['latency_ms']:.2f} ms</p>
        {''.join(fields)}</details>"""


def render(run):
    stats = run["summary"]["overall"]
    config = run["config"]
    label = config.get("model") or config.get("file") or "run"
    tags = []
    for tag, group in run["summary"]["tags"].items():
        tags.append(f"""<tr><th scope="row">{escape(tag)}</th><td>{group['trials']}</td>
            <td>{group['pass_rate']:.1%}</td><td>{group['mean_score']:.1%}</td></tr>""")
    rows = sorted(run["results"], key=lambda row: row["passed"])
    cases = "".join(_case(row) for row in rows)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>EvalBench · {escape(label)}</title><style>{STYLE}</style>
    <main><header><strong>EVALBENCH</strong><code>{escape(label)}</code></header>
    <h1>{stats['passed']} of {stats['trials']} passed</h1>
    <meter aria-label="Pass rate" value="{stats['pass_rate']}"></meter>
    <div class="line"><span><b>{stats['pass_rate']:.1%}</b> pass rate</span>
    <span>{stats['mean_score']:.1%} mean score</span><span>{stats['errors']} errors</span>
    <span>{stats['unstable_cases']} unstable cases</span></div>
    <h2>Results by tag</h2><table><thead><tr><th>Tag</th><th>Trials</th>
    <th>Passed</th><th>Mean score</th></tr></thead><tbody>{''.join(tags)}</tbody></table>
    <h2>Trial details</h2><p>Failures first. Expand a row to inspect the evidence.</p>
    {cases}<p>Suite <code>{escape(run['suite'][:12])}</code> · {escape(run['created'])}</p>
    </main></html>"""
