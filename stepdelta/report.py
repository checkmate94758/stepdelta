"""Render readable, deterministic console and GitHub Markdown reports."""
import html
import unicodedata


def _clean(value: str) -> str:
    return "".join(c if unicodedata.category(c) not in {"Cc", "Cf", "Cs"} else " "
                   for c in value).strip()


def _cell(value: str) -> str:
    # Render arbitrary labels as literal text, even in Markdown table cells.
    escaped = html.escape(_clean(value))
    return "".join(f"&#{ord(c)};" if c in "\\|`*_[]~!@" else c for c in escaped)


def _seconds(value, delta=False):
    if value is None:
        return "—"
    if value and abs(value) < 0.001:
        return f"{value:+.6f}s" if delta else f"{value:.6f}s"
    body = f"{value:.3f}".rstrip("0").rstrip(".")
    return ("+" if delta and value > 0 else "") + body + "s"


def _summary(side):
    reruns = "unknown" if side["reruns"] is None else side["reruns"]
    noun = "rerun" if reruns == 1 else "reruns"
    return (f'{_seconds(side["span"])} span | {_seconds(side["job_seconds"])} job time | '
            f'{side["timed"]}/{side["jobs"]} timed | {reruns} {noun} | '
            f'{side["failed"]} failed jobs')


def _cells(row):
    name = row["job"] if row["kind"] == "job" else f'{row["job"]} / {row["name"]}'
    was, now = row["before_result"], row["after_result"]
    status = now if was == now else f'{was or "—"} → {now or "—"}'
    if row["status"] != "matched":
        status = f'{row["status"]} ({now or was})'
    if row["flagged"]:
        status += " [slow]"
    elif row.get("ambiguous"):
        status += " [uncertain]"
    return (name, _seconds(row["before"]), _seconds(row["after"]),
            _seconds(row["delta"], True), status)


def render_table(report, *, markdown=False):
    limits = report["thresholds"]
    heading = "## " if markdown else ""
    bullet = "- " if markdown else ""
    lines = [heading + "Stepdelta", ""]
    for key in ("baseline", "current"):
        lines.append(f"{bullet}{key.title():8}  {_summary(report[key])}")
    lines.append(f'{bullet}Slowdowns require {limits["seconds"]:g}s and '
                 f'{limits["percent"]:g}% on unambiguous successful pairs')
    for label in ("baseline", "current"):
        for job in report[label]["earlier_attempts"]:
            note = (f'{label.title()} · {job["name"]} · earlier attempt {job["attempt"]} '
                    f'used {_seconds(job["seconds"])} ({job["result"]} → {job["final_result"]})')
            lines.append(bullet + (_cell(note) if markdown else _clean(note)))
    for kind in ("job", "step"):
        rows = [r for r in report["rows"] if r["kind"] == kind]
        if not rows:
            continue
        rows.sort(key=lambda r: (not r["flagged"], r["delta"] is None, -(r["delta"] or 0)))
        cells = [(kind.title(), "Before", "After", "Change", "Result")]
        cells.extend(_cells(r) for r in rows)
        lines.append("")
        if markdown:
            lines.extend("| " + " | ".join(map(_cell, row)) + " |" for row in cells)
            lines.insert(len(lines) - len(rows), "| --- | ---: | ---: | ---: | --- |")
        else:
            widths = [max(len(_clean(s)) for s in column) for column in zip(*cells)]
            for row in cells:
                lines.append("  ".join(_clean(s).rjust(w) if i in (1, 2, 3)
                                       else _clean(s).ljust(w)
                                       for i, (w, s) in enumerate(zip(widths, row))).rstrip())
    if report["warnings"]:
        lines.append("")
        for warning in report["warnings"]:
            lines.append(bullet + "Note: " + (_cell(warning) if markdown else _clean(warning)))
    return "\n".join(lines)
