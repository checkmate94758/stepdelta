"""Normalize GitHub CLI and REST jobs without dropping duplicate names."""

import re
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class Step:
    name: str
    start: datetime | None
    end: datetime | None
    conclusion: str

    @property
    def seconds(self) -> float | None:
        if self.start is None or self.end is None or self.conclusion == "skipped":
            return None
        return (self.end - self.start).total_seconds()


@dataclass(frozen=True)
class Job(Step):
    attempt: int | None = None
    steps: tuple[Step, ...] = ()
    job_id: int | None = None
    run_id: int | None = None
    runner_id: int | None = None
    created: datetime | None = None
    unassigned: bool = False

    @property
    def seconds(self) -> float | None:
        # A cancelled job can have start and end timestamps even when GitHub
        # never recorded a runner. Preserve those times for the elapsed span.
        return None if self.unassigned else super().seconds


def _integer(value, field: str, minimum: int) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{field} must be an integer >= {minimum}")
    return value


def _records(data) -> list:
    if isinstance(data, dict):
        data = [data]
    elif not isinstance(data, list):
        raise ValueError("expected a jobs object or an array of jobs or pages")
    elif not any(isinstance(item, dict) and "jobs" in item for item in data):
        return data

    # With gh api --paginate --slurp, total_count describes the whole run.
    records = []
    expected = 0
    for i, page in enumerate(data):
        if not isinstance(page, dict) or not isinstance(page.get("jobs"), list):
            raise ValueError(f"page[{i}].jobs must be an array")
        count = _integer(page.get("total_count", 0), f"page[{i}].total_count", 0)
        expected = max(expected, count)
        records.extend(page["jobs"])
    if expected > len(records):
        raise ValueError(
            f"incomplete export: got {len(records)} of {expected} jobs. "
            "Fetch all pages with gh api --paginate --slurp"
        )
    return records


_STAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.([0-9]+))?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def _timestamp(value, field: str) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, str) and (match := _STAMP.fullmatch(value)):
        # Python 3.10 only accepts three or six fractional digits.
        if fraction := match[1]:
            micros = fraction[:6].ljust(6, "0")
            value = value[:match.start(1)] + micros + value[match.end(1):]
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            stamp = stamp.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
        else:
            # gh serializes unset Go time.Time fields as the year-one instant.
            return None if stamp == datetime.min.replace(tzinfo=timezone.utc) else stamp
    raise ValueError(f"{field} must be an ISO 8601 timestamp with a timezone")


def _timing(row, path: str) -> dict:
    if not isinstance(row, dict):
        raise ValueError(f"{path} must be an object")
    name = row.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{path}.name must be a non-empty string")
    for field in ("conclusion", "status"):
        if row.get(field) is not None and not isinstance(row[field], str):
            raise ValueError(f"{path}.{field} must be a string or null")
    result = row.get("conclusion") or row.get("status") or "unknown"
    start = _timestamp(row.get("started_at", row.get("startedAt")), f"{path}.started_at")
    end = _timestamp(row.get("completed_at", row.get("completedAt")), f"{path}.completed_at")
    if start is not None and end is not None and end < start:
        raise ValueError(f"{path} ends before it starts")
    if result == "skipped":
        start = end = None
    return dict(name=name, start=start, end=end, conclusion=result)


def parse_jobs(data) -> list[Job]:
    """Parse one decoded export, preserving job and step order across pages."""
    jobs = []
    run_id = None
    seen_ids = set()
    for i, row in enumerate(_records(data)):
        path = f"jobs[{i}]"
        timing = _timing(row, path)
        job_id = row.get("id")
        if job_id is None:
            job_id = row.get("databaseId")
        if job_id is not None:
            _integer(job_id, f"{path}.id", 1)
            if job_id in seen_ids:
                raise ValueError(f"{path} repeats a job ID. Check for duplicate pages and "
                                 "export the run again.")
            seen_ids.add(job_id)
        current = row.get("run_id")
        if current is not None:
            _integer(current, f"{path}.run_id", 1)
            if run_id is not None and current != run_id:
                raise ValueError(f"{path}.run_id differs from earlier jobs in this export")
            run_id = current
        runner_id = row.get("runner_id")
        if runner_id is not None:
            _integer(runner_id, f"{path}.runner_id", 0)
        created = _timestamp(row.get("created_at"), f"{path}.created_at")
        attempt = row.get("run_attempt")
        if attempt is not None:
            _integer(attempt, f"{path}.run_attempt", 1)
        steps = row.get("steps")
        if steps is None:
            steps = []
        if not isinstance(steps, list):
            raise ValueError(f"{path}.steps must be an array or null")
        parsed = tuple(
            Step(**_timing(step, f"{path}.steps[{j}]"))
            for j, step in enumerate(steps)
        )
        # Require positive evidence for the REST placeholder shape. In
        # particular, missing runner fields in gh CLI exports are inconclusive.
        unassigned = (
            runner_id == 0 and row.get("runner_name") in (None, "")
            and row.get("status") == "completed" and row.get("conclusion") == "cancelled"
            and row.get("steps") == [] and created is not None
            and created == timing["start"] and timing["end"] is not None
        )
        jobs.append(Job(**timing, attempt=attempt, steps=parsed, job_id=job_id,
                        run_id=current, runner_id=runner_id, created=created,
                        unassigned=unassigned))
    return jobs
