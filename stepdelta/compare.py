"""Compare final attempts while accounting for all observed runner time."""
from collections import Counter, defaultdict
from math import isfinite

from .parse import Job, Step


def _indexed(items: list[Job] | tuple[Step, ...]):
    """Group repeated labels by occurrence, without conflating suffix-like names."""
    counts = Counter()
    result = {}
    for item in items:
        counts[item.name] += 1
        result[(item.name, counts[item.name])] = item
    return result


def _summarize(jobs: list[Job], label: str, warnings: list[str]):
    if not jobs:
        raise ValueError(f"{label} has no jobs")
    groups = defaultdict(list)
    for job in jobs:
        groups[job.name].append(job)
    known = all(j.attempt is not None for j in jobs)
    gaps = False
    latest = []
    reruns = 0
    prior = []
    for name, group in groups.items():
        attempts = {job.attempt for job in group}
        if None not in attempts and max(attempts) > len(attempts):
            gaps = True
        if len(attempts) > 1 and None not in attempts:
            if len(attempts) != len(group):
                raise ValueError(f"{label} has ambiguous duplicate jobs across attempts: {name!r}")
            final = max(group, key=lambda j: j.attempt)
            latest.append(final)
            for job in sorted(group, key=lambda j: j.attempt):
                if job != final:
                    prior.append({"name": name, "attempt": job.attempt,
                                  "seconds": job.seconds, "result": job.conclusion,
                                  "final_result": final.conclusion})
            reruns += len(group) - 1
        else:
            latest.extend(group)
            if len(group) > 1:
                warnings.append(f"{label} has repeated job names. Matched by occurrence.")
    timed = [j for j in jobs if j.seconds is not None]
    if any(j.seconds is None and j.conclusion != "skipped" for j in jobs):
        warnings.append(f"{label} has missing times. Totals cover timed jobs only.")
    if not known:
        warnings.append(f"{label} lacks some attempt numbers. Rerun count unavailable.")
    if gaps:
        warnings.append(f"{label} has gaps in attempt numbers. Earlier attempts may be "
                        "missing. Export with filter=all for rerun totals.")
    if reruns:
        warnings.append(f"{label} totals include earlier attempts. Rows compare final attempts.")
    if any(len({s.name for s in j.steps}) < len(j.steps) for j in latest):
        warnings.append(f"{label} has repeated step names. Matched by occurrence.")
    if any(not j.steps and j.conclusion != "skipped" for j in latest):
        warnings.append(f"{label} has jobs without step details.")
    span = None
    if timed:
        span = (max(j.end for j in timed) - min(j.start for j in timed)).total_seconds()
    return _indexed(latest), {
        "jobs": len(jobs),
        "timed": len(timed),
        "span": span,
        "job_seconds": sum(j.seconds for j in timed) if timed else None,
        "reruns": reruns if known and not gaps else None,
        "earlier_attempts": prior,
        "failed": sum(j.conclusion in {"failure", "timed_out", "startup_failure"}
                      for j in latest),
    }


def compare(baseline: list[Job], current: list[Job], *,
            seconds: float = 10, percent: float = 20) -> dict:
    """Flag slower, successful pairs meeting both thresholds."""
    if not all(isfinite(x) and x >= 0 for x in (seconds, percent)):
        raise ValueError("thresholds must be finite and non-negative")
    warnings = []
    left, a = _summarize(baseline, "Baseline", warnings)
    right, b = _summarize(current, "Current", warnings)
    rows = []

    def add(kind, job, name, before, after):
        old = before.seconds if before else None
        new = after.seconds if after else None
        delta = round(new - old, 6) if old is not None and new is not None else None
        flag = (delta is not None and delta > 0 and delta >= seconds
                and delta * 100 >= old * percent
                and before.conclusion == after.conclusion == "success")
        rows.append({
            "kind": kind, "job": job, "name": name,
            "before": old, "after": new, "delta": delta,
            "status": "added" if not before else "removed" if not after else "matched",
            "before_result": before.conclusion if before else None,
            "after_result": after.conclusion if after else None, "flagged": flag,
        })

    def pairs(old, new):
        for name, occurrence in sorted(old.keys() | new.keys()):
            key = name, occurrence
            multiple = (name, 2) in old or (name, 2) in new
            label = f"{name} [{occurrence}]" if multiple else name
            yield label, old.get(key), new.get(key)

    for name, before, after in pairs(left, right):
        add("job", name, name, before, after)
        old = _indexed(before.steps if before else ())
        new = _indexed(after.steps if after else ())
        for step, x, y in pairs(old, new):
            add("step", name, step, x, y)

    return {
        "baseline": a, "current": b, "rows": rows,
        "warnings": list(dict.fromkeys(warnings)),
        "thresholds": {"seconds": seconds, "percent": percent},
    }
