"""Render readable, deterministic console and GitHub Markdown reports."""
import html
import re
import unicodedata


def _clean(value: str) -> str:
    return "".join(c if c.isprintable() else " " for c in value).strip()


def _width(value: str) -> int:
    """Approximate terminal columns, including CJK and combining accents."""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
               for c in value if not unicodedata.combining(c))


def _cell(value: str) -> str:
    # Render arbitrary labels as literal text, even in Markdown table cells.
    escaped = "".join(f"&#{ord(c)};" if c in "\\|`*_[]~!@#:$" else html.escape(c)
                      for c in _clean(value))
    return re.sub(r"(?i)\b(www)\.", r"\1&#46;", escaped)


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
    cancelled = f' | {side["cancelled"]} cancelled' if side.get("cancelled") else ""
    return (f'{_seconds(side["span"])} span | {_seconds(side["job_seconds"])} job time | '
            f'{side["timed"]}/{side["jobs"]} timed | {reruns} {noun} | '
            f'{side["failed"]} failed jobs{cancelled}')


def interval_notes(report: dict) -> list[str]:
    """Show the longest observed gaps. Escape names in each output renderer."""
    notes = []
    for key in ("baseline", "current"):
        for field, description in (
            ("start_delays", "from creation to start"),
            ("unassigned_cancellations", "to cancellation without a recorded runner"),
        ):
            intervals = report[key].get(field)
            if not intervals:
                continue
            item = intervals[0]
            rank = f" (longest of {len(intervals)})" if len(intervals) > 1 else ""
            attempt = f' · attempt {item["attempt"]}' if item["attempt"] is not None else ""
            notes.append(f'{key.title()} · {_seconds(item["seconds"])} {description}{rank}'
                         f' · {item["name"]}{attempt}')
    if any(report[key].get("start_delays") for key in ("baseline", "current")):
        notes.append("Start delays may include scheduling or approvals. "
                     "They never trigger slowdown alerts.")
    return notes


def _cells(row):
    name = row["job"] if row["kind"] == "job" else f'{row["job"]} / {row["name"]}'
    if row["kind"] == "step" and (" / " in row["job"] or " / " in row["name"]):
        name = f'Job {row["job"]!r} / Step {row["name"]!r}'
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
    for note in interval_notes(report):
        lines.append(bullet + (_cell(note) if markdown else _clean(note)))
    for label in ("baseline", "current"):
        for job in report[label]["earlier_attempts"]:
            elapsed = f'used {_seconds(job["seconds"])}' if job["seconds"] is not None else "untimed"
            note = (f'{label.title()} · {job["name"]} · earlier attempt {job["attempt"]} '
                    f'{elapsed} ({job["result"]} → {job["final_result"]})')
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
            clean = [tuple(map(_clean, row)) for row in cells]
            widths = [max(map(_width, column)) for column in zip(*clean, strict=True)]
            for row in clean:
                padded = []
                for i, (width, text) in enumerate(zip(widths, row, strict=True)):
                    gap = " " * (width - _width(text))
                    padded.append(gap + text if i in (1, 2, 3) else text + gap)
                lines.append("  ".join(padded).rstrip())
    if report["warnings"]:
        lines.append("")
        for warning in report["warnings"]:
            lines.append(bullet + "Note: " + (_cell(warning) if markdown else _clean(warning)))
    return "\n".join(lines).replace("##[", "# #[")
