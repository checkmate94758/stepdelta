"""Compare final attempts while accounting for all observed runner time."""
from collections import Counter, defaultdict
from math import fsum, isfinite

from .parse import Job, Step

_COPY_OUTCOMES = {"success", "failure", "neutral", "timed_out", "cancelled"}


def _indexed(items: list[Job] | tuple[Step, ...]):
    """Group repeated labels by occurrence, without conflating suffix-like names."""
    counts: Counter[str] = Counter()
    result = {}
    for item in items:
        counts[item.name] += 1
        result[(item.name, counts[item.name])] = item
    return result


def _separate_copies(group: list[Job]):
    """A partial rerun can list old work again under a new job ID."""
    candidates = defaultdict(list)
    for job in group:  # All rows here have the same display name.
        if (job.run_id and job.job_id and job.runner_id and job.attempt and job.created
                and job.start and job.end and job.conclusion in _COPY_OUTCOMES):
            key = (job.run_id, job.runner_id, job.start, job.end, job.conclusion, job.steps)
            candidates[key].append((job.attempt, job.job_id, job.created))

    carried_ids: set[int] = set()
    for (_, _, start, end, _, _), matches in candidates.items():
        if (len(matches) < 2 or len({attempt for attempt, _, _ in matches}) != len(matches)
                or len({job_id for _, job_id, _ in matches}) != len(matches)):
            continue
        (_, _, first_created), *later = sorted(matches)
        # The original existed before execution. Every copy was created after
        # that exact execution finished. Matching names or IDs alone won't do.
        if first_created <= start and all(created > end for _, _, created in later):
            carried_ids.update(job_id for _, job_id, _ in later)

    kept = [j for j in group if j.job_id not in carried_ids]
    carried = [j for j in group if j.job_id in carried_ids]
    intervals = defaultdict(set)
    uncertain = False
    for job in kept:
        if job.created and job.start and job.created > job.start:
            uncertain = True
        if job.start and job.end and job.attempt:
            intervals[job.start, job.end].add(job.attempt)
    return kept, carried, uncertain or any(len(a) > 1 for a in intervals.values())


def _start_intervals(executions: list[Job]):
    """Describe observable intervals without assuming a queueing cause."""
    delays: list[dict] = []
    unassigned: list[dict] = []
    for job in executions:
        if job.created is None or job.end is None or job.start is None:
            continue
        if job.unassigned:
            target, end = unassigned, job.end
        elif job.runner_id and job.created <= job.start and job.seconds is not None:
            target, end = delays, job.start
        else:
            continue
        target.append({"name": job.name, "attempt": job.attempt,
                       "seconds": (end - job.created).total_seconds()})
    for group in (delays, unassigned):
        group.sort(key=lambda item: (-item["seconds"], item["name"], item["attempt"] or 0))
    return delays, unassigned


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
    executions = []
    carried = []
    uncertain = set()
    for name, group in groups.items():
        attempts = {job.attempt for job in group if job.attempt is not None}
        if all(job.attempt is not None for job in group) and max(attempts) > len(attempts):
            gaps = True
        group, copies, suspect = _separate_copies(group)
        executions.extend(group)
        carried.extend(copies)
        if suspect:
            uncertain.add(name)
        attempts = {job.attempt for job in group}
        if len(attempts) > 1 and None not in attempts:
            if len(attempts) != len(group):
                raise ValueError(f"{label} has ambiguous duplicate jobs across attempts. "
                                 "Include matrix values in job names.")
            final = max(group, key=lambda j: j.attempt)
            latest.append(final)
            for job in sorted(group, key=lambda j: j.attempt):
                if job != final:
                    prior.append({"name": name, "attempt": job.attempt,
                                  "seconds": job.seconds, "result": job.conclusion,
                                  "final_result": final.conclusion})
            reruns += max(0, sum(j.conclusion != "skipped" for j in group) - 1)
        else:
            latest.extend(group)
            if len(group) > 1:
                warnings.append(f"{label} has repeated job names. These jobs and their "
                                "steps are shown by occurrence and cannot trigger alerts.")
    timed = [j for j in executions if j.seconds is not None]
    delays, unassigned = _start_intervals(executions)
    if unassigned:
        noun = "cancellation" if len(unassigned) == 1 else "cancellations"
        warnings.append(f"{label} had {len(unassigned)} {noun} with no recorded runner or "
                        "steps. These intervals count toward elapsed span only.")
    carried_seconds = fsum(j.seconds for j in carried)
    if carried:
        noun = "record" if len(carried) == 1 else "records"
        warnings.append(f"{label} excluded {len(carried)} carried-over job {noun} "
                        f"({carried_seconds:g}s) from job and rerun totals.")
    if uncertain:
        warnings.append(f"{label} has possible carry-overs without enough evidence to "
                        "exclude them. Job time may count work twice. Affected rows "
                        "cannot trigger alerts and the rerun count is unknown.")
    if any(j.seconds is None and not j.unassigned and j.conclusion != "skipped"
           for j in executions):
        warnings.append(f"{label} has missing times. Totals cover timed jobs only.")
    if not known:
        warnings.append(f"{label} lacks some attempt numbers. Rerun count unavailable.")
    if gaps:
        warnings.append(f"{label} has gaps in attempt numbers. Earlier attempts may be "
                        "missing. Export with filter=all for rerun totals.")
    if prior:
        warnings.append(f"{label} totals include earlier attempts. Rows compare final attempts.")
    if any(len({s.name for s in j.steps}) < len(j.steps) for j in latest):
        warnings.append(f"{label} has repeated step names. These steps are shown by "
                        "occurrence and cannot trigger alerts.")
    if any(not j.steps and not j.unassigned and j.conclusion != "skipped" for j in latest):
        warnings.append(f"{label} has jobs without step details.")
    span = None
    observed = [j for j in executions if j.seconds is not None or j.unassigned]
    if observed:
        span = (max(j.end for j in observed) - min(j.start for j in observed)).total_seconds()
    return _indexed(latest), uncertain, {
        "records": len(jobs),
        "jobs": len(executions),
        "carried_over": len(carried),
        "carried_seconds": carried_seconds,
        "timed": len(timed),
        "span": span,
        "job_seconds": fsum(j.seconds for j in timed) if timed else None,
        "start_delays": delays,
        "unassigned_cancellations": unassigned,
        "reruns": reruns if known and not gaps and not uncertain else None,
        "earlier_attempts": prior,
        "cancelled": sum(j.conclusion == "cancelled" for j in latest),
        "failed": sum(j.conclusion in {"failure", "timed_out", "startup_failure"}
                      for j in latest),
    }


def compare(baseline: list[Job], current: list[Job], *,
            seconds: float = 10, percent: float = 20) -> dict:
    """Flag slower, successful pairs meeting both thresholds."""
    if not all(isfinite(x) and x >= 0 for x in (seconds, percent)):
        raise ValueError("thresholds must be finite and non-negative")
    warnings: list[str] = []
    left, uncertain_left, a = _summarize(baseline, "Baseline", warnings)
    right, uncertain_right, b = _summarize(current, "Current", warnings)
    uncertain = uncertain_left | uncertain_right
    rows = []

    def add(kind, job, name, before, after, ambiguous):
        old = before.seconds if before else None
        new = after.seconds if after else None
        delta = round(new - old, 6) if old is not None and new is not None else None
        flag = (not ambiguous and delta is not None and delta > 0 and delta >= seconds
                and delta * 100 >= old * percent
                and before.conclusion == after.conclusion == "success")
        rows.append({
            "kind": kind, "job": job, "name": name,
            "before": old, "after": new, "delta": delta,
            "status": "added" if not before else "removed" if not after else "matched",
            "before_result": before.conclusion if before else None,
            "after_result": after.conclusion if after else None,
            "ambiguous": ambiguous, "flagged": flag,
        })

    def pairs(old, new):
        keys = old.keys() | new.keys()
        labels = {name for name, _ in keys}
        for name, occurrence in sorted(keys):
            key = name, occurrence
            multiple = (name, 2) in old or (name, 2) in new
            label = f"{name} [{occurrence}]" if multiple else name
            if multiple:
                while label in labels:
                    label += "*"
                labels.add(label)
            yield label, old.get(key), new.get(key), multiple

    for name, before, after, multiple in pairs(left, right):
        ambiguous = multiple or name in uncertain
        add("job", name, name, before, after, ambiguous)
        old = _indexed(before.steps if before else ())
        new = _indexed(after.steps if after else ())
        for step, x, y, repeated in pairs(old, new):
            add("step", name, step, x, y, ambiguous or repeated)

    return {
        "baseline": a, "current": b, "rows": rows,
        "warnings": list(dict.fromkeys(warnings)),
        "thresholds": {"seconds": seconds, "percent": percent},
    }
