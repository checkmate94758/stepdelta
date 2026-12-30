"""Render a Stepdelta comparison without network calls, scripts or dependencies."""

import math
from html import escape

from .report import interval_notes

_STYLE = """
:root{color-scheme:light;--ink:#132f3b;--soft:#496170;--line:#d7e2e5;
 --old:#718697;--new:#00766f;--bad:#a43b1e;--good:#006b55}
*{box-sizing:border-box}
body{margin:0;background:white;color:var(--ink);font:15px/1.45 system-ui,sans-serif;
 font-variant-numeric:tabular-nums}
main{max-width:1100px;margin:auto;padding:28px 4% 42px;box-sizing:content-box}
header,nav,.headline,footer{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}
header{padding-bottom:16px;border-bottom:1px solid var(--line)}
header strong{font-weight:600;font-size:16px}
a{color:var(--good);text-decoration:underline;text-underline-offset:3px}
a:focus-visible{outline:3px solid var(--ink);outline-offset:4px}
h1,h2,p,dl,dd{margin:0}
h1{font-size:clamp(26px,4vw,36px);letter-spacing:-.025em;line-height:1.2}
h2{font-size:22px;letter-spacing:-.035em}
.headline{padding:25px 0 16px}
.muted,small,footer{font-size:13px;color:var(--soft);font-weight:450}
.stats{display:grid;grid-template-columns:repeat(2,1fr);background:white;
 border:1px solid var(--line);border-radius:4px}
.stats div{padding:18px 22px}
.stats div+div{border-left:1px solid var(--line)}
dt{font-size:14px;font-weight:650;color:var(--soft)}
dd{font-size:clamp(22px,3vw,32px);letter-spacing:-.025em;font-weight:700}
dd span{font-size:15px;letter-spacing:normal;margin-left:10px;white-space:nowrap}
.up,.failed{color:var(--bad)}
.down{color:var(--good)}
aside{background:#fafafa;border-left:2px solid #b97415;padding:12px 15px;
 margin-top:16px;overflow-wrap:anywhere}
ul{margin:6px 0 0;padding-left:20px}
section{margin-top:26px;scroll-margin:16px}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{text-align:right;vertical-align:middle;padding:10px 12px;border-bottom:1px solid var(--line)}
th:first-child{text-align:left}
thead th{color:var(--soft);font-size:13px;font-weight:600}
tbody th{font-weight:600}
tbody tr:hover{background:#edf5f6}
.overview{margin-top:8px}
.intervals{margin-top:14px;overflow-wrap:anywhere}
.intervals li{margin:3px 0}
.times{table-layout:fixed;background:white;border-top:2px solid var(--ink);margin-top:10px}
.times thead th:first-child{width:39%}
.times th,.times td{overflow-wrap:anywhere}
.times small{display:block}
.times td{font-weight:600}
.bar{margin-top:4px;display:block;background:#e9eef0;height:5px;border-radius:2px}
.bar i{display:block;height:100%;border-radius:inherit}
.old i,.old-label:before{background:var(--old)}
.new i,.new-label:before{background:var(--new)}
.old-label:before,.new-label:before{display:inline-block;content:"";width:8px;height:8px;margin-right:6px}
.flag{font-size:12px;font-weight:650;color:var(--bad);display:block}
footer{margin-top:22px}
@media(max-width:640px){
 main{padding:16px 3% 26px}
 .stats div{padding:12px}
 dd span{display:block;margin:0}
 th,td{padding:9px 5px}
 thead th,small,.overview{font-size:12px}
 .times thead th:first-child{width:34%}
 .times{font-size:13px}
 .old-label:before,.new-label:before{display:none}
}
@media(max-width:470px){
 .times thead th:first-child{width:0;padding:0;visibility:hidden}
 .times thead tr,.times tbody tr{display:grid;grid-template-columns:repeat(3,1fr)}
 .times th:first-child{grid-column:1/-1;border:0;padding-bottom:0}
 .times thead th:first-child{height:0;padding:0}
 .times thead th:first-child,.times th small{width:auto}
 .times td,.times thead th{text-align:left}
 .overview th,.overview td{padding:8px 2px}
}
@media print{
 body{background:white;print-color-adjust:exact;-webkit-print-color-adjust:exact}
 main{padding:0}
 nav,footer a{display:none}
 tr,.stats,aside{break-inside:avoid}
 h2{break-after:avoid}
}
"""


def _text(value: str) -> str:
    # Repository-controlled labels can contain markup and direction overrides.
    cleaned = "".join(ch if ch.isprintable() else " " for ch in value)
    return f"<bdi>{escape(cleaned)}</bdi>"


def _duration_text(seconds: float | None, signed: bool = False) -> str:
    if seconds is None:
        return "—"
    if not math.isfinite(seconds):
        raise ValueError("Durations must be finite")
    prefix = "−" if seconds < 0 else "+" if signed and seconds > 0 else ""
    amount = abs(seconds)
    if 0 < amount < 0.001:
        return f"{prefix}<1ms"
    if amount < 1 and amount:
        return f"{prefix}{amount * 1000:.0f}ms"
    value = f"{amount:,.3f}".rstrip("0").rstrip(".")
    return f"{prefix}{value}s"


def _duration(seconds: float | None, signed: bool = False) -> str:
    return escape(_duration_text(seconds, signed))


def _change(delta: float | None) -> str:
    if delta is None:
        return '<span class="muted">—</span>'
    tone = "up" if delta > 0 else "down" if delta < 0 else "muted"
    return f'<span class="{tone}">{_duration(delta, signed=True)}</span>'


def _metric(title: str, before: float | None, after: float | None) -> str:
    delta = None if before is None or after is None else after - before
    return (
        f"<div><dt>{title}</dt><dd>{_duration(after)}{_change(delta)}</dd>"
        f"<small>Baseline {_duration(before)}</small></div>"
    )


def _counts(title: str, run: dict) -> str:
    values = [run.get(key, 0) for key in ("jobs", "timed", "failed", "cancelled", "reruns")]
    cells = "".join(f"<td>{int(v) if v is not None else '—'}</td>" for v in values)
    return f'<tr><th scope="row">{title}</th>{cells}</tr>'


def _time_cell(seconds: float | None, maximum: float, tone: str) -> str:
    if seconds is None:
        return '<td class="muted">—</td>'
    width = seconds / maximum * 100 if maximum else 0
    return (
        f"<td>{_duration(seconds)}"
        f'<span aria-hidden="true" class="bar {tone}">'
        f'<i style="width:{width:.3f}%"></i></span></td>'
    )


def _result(value: str | None) -> str:
    if value is None:
        return "—"
    tone = "failed" if value in {"failure", "timed_out", "action_required", "startup_failure",
                                 "cancelled"} else ""
    return f'<span class="{tone}">{_text(value.replace("_", " "))}</span>'


def _row(row: dict, maximum: float) -> str:
    label = _text(row["name"])
    if row["kind"] == "step":
        label = f'<small>{_text(row["job"])}</small>{label}'
    before, after = row["before_result"], row["after_result"]
    result = _result(after) if before == after else f"{_result(before)} → {_result(after)}"
    flag = '<span class="flag">Flagged</span>' if row["flagged"] else ""
    if row.get("ambiguous"):
        flag = '<small>Uncertain match</small>'
    change = _change(row["delta"])
    if row["status"] in {"added", "removed"}:
        change = _text(row["status"].capitalize())
    return (
        f'<tr><th scope="row">{label}<small>{result}</small></th>'
        + _time_cell(row["before"], maximum, "old")
        + _time_cell(row["after"], maximum, "new")
        + f"<td>{change}{flag}</td></tr>"
    )


def _section(kind: str, rows: list[dict]) -> str:
    if not rows:
        return ""
    ordered = sorted(rows, key=lambda r: (r["delta"] is None, -abs(r["delta"] or 0)))
    maximum = max(max(row["before"] or 0, row["after"] or 0) for row in rows)
    body = "".join(_row(row, maximum) for row in ordered)
    return f"""
<section id="{kind}s" aria-labelledby="{kind}-heading">
<h2 id="{kind}-heading">{kind.title()}s <small>{len(rows)}</small></h2>
<table class="times" aria-labelledby="{kind}-heading">
<thead><tr><th scope="col">{kind.title()} and result</th>
<th scope="col" class="old-label">Baseline</th><th scope="col" class="new-label">Current</th>
<th scope="col">Change</th></tr></thead>
<tbody>{body}</tbody></table>
</section>"""


def render_html(report: dict) -> str:
    """Build a portable comparison of two workflow runs, ordered by absolute change."""
    before, after = report["baseline"], report["current"]
    groups = {k: [r for r in report["rows"] if r["kind"] == k] for k in ("job", "step")}
    links = "".join(f'<a href="#{k}s">{k.title()}s</a>' for k, rows in groups.items() if rows)
    details = "".join(_section(k, rows) for k, rows in groups.items() if rows)
    notes = ""
    intervals = "".join(f"<li>{_text(note)}</li>" for note in interval_notes(report))
    if intervals:
        intervals = f'<ul class="intervals">{intervals}</ul>'
    warnings = list(report["warnings"])
    for label in ("baseline", "current"):
        for job in report[label].get("earlier_attempts", ()):
            warnings.append(f'{label.title()} · {job["name"]} · attempt {job["attempt"]} '
                            f'({job["result"]}, {_duration_text(job["seconds"])}) '
                            f'→ final result {job["final_result"]}')
    criteria = ""
    if limits := report.get("thresholds"):
        criteria = _text('Flags require two successful results, an unambiguous match and '
                         f'an increase of at least {limits["seconds"]:g}s and {limits["percent"]:g}%.')
    if warnings:
        items = "".join(f"<li>{_text(w)}</li>" for w in warnings)
        notes = f"<aside><strong>Check before comparing</strong><ul>{items}</ul></aside>"
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Workflow comparison · Stepdelta</title>
<style>{_STYLE}</style>
</head>
<body><main id="top">
<header><strong>Stepdelta</strong><nav aria-label="Report sections">{links}</nav></header>
<div class="headline"><h1>Workflow comparison</h1><span class="muted">GitHub Actions</span></div>
<dl class="stats">
{_metric("Elapsed span", before["span"], after["span"])}
{_metric("Summed job time", before["job_seconds"], after["job_seconds"])}
</dl>
<table class="overview" aria-label="Run totals">
<thead><tr><th scope="col">Run</th><th scope="col">Jobs</th><th scope="col">Timed</th>
<th scope="col">Failed</th><th scope="col">Cancelled</th><th scope="col">Reruns</th></tr></thead>
<tbody>{_counts("Baseline", before)}{_counts("Current", after)}</tbody></table>
{intervals}
{notes}
<section aria-label="Reading this comparison" class="muted">
<p>Elapsed span runs from the first recorded job start to the last finish. Summed job time counts overlapping jobs separately.</p>
<p>Largest absolute changes appear first. Bars share a scale within each table. A dash means unavailable.</p>
<p>{criteria}</p>
</section>
{details or '<p>No jobs or steps to compare.</p>'}
<footer><span>Stepdelta · Local report</span><a href="#top">Back to top ↑</a></footer>
</main></body></html>
""".replace("##[", "&#35;&#35;[")
