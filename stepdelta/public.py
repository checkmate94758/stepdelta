"""Read two completed public GitHub Actions runs, without credentials or logs."""

import json
import re
from contextlib import closing
from http.client import HTTPException, HTTPSConnection

from . import __version__
from .parse import Job, parse_jobs

_RUN = re.compile(
    r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9_.-]{1,100})"
    r"/actions/runs/([1-9][0-9]{0,18})/?"
)
_HEADERS = {
    "User-Agent": f"stepdelta/{__version__}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2026-03-10",
}
_PAGE = 100
_MAX_JOBS = 2500
_MAX_RESPONSE = 8 * 1024 * 1024
_MAX_TOTAL = 32 * 1024 * 1024
_LIMIT = "GitHub denied access or rate-limited requests. Try later or use local exports."


def _link(url: str) -> tuple[str, int]:
    match = _RUN.fullmatch(url) if isinstance(url, str) else None
    if match:
        owner, repo, number = match.groups()
        if (
            not owner.endswith("-") and "--" not in owner
            and repo.strip(".") and not repo.lower().endswith(".git")
        ):
            return f"{owner}/{repo}".lower(), int(number)
    raise ValueError("expected a public GitHub run link ending in /OWNER/REPO/actions/runs/ID")


class _API:
    def __init__(self, connection: HTTPSConnection):
        self.connection = connection
        self.remaining = _MAX_TOTAL
        self.exhausted = False

    def get(self, path: str) -> dict:
        if self.exhausted:
            raise ValueError(_LIMIT)
        limit = min(_MAX_RESPONSE, self.remaining)
        too_large = "GitHub response exceeds public mode limits. Use local exports."
        if not limit:
            raise ValueError(too_large)
        self.connection.request("GET", path, headers=_HEADERS)
        with self.connection.getresponse() as response:
            if response.status in (403, 429):
                raise ValueError(_LIMIT)
            if response.status == 404:
                raise ValueError("GitHub run not found or unavailable publicly.")
            if 300 <= response.status < 400:
                raise ValueError("GitHub redirected the request. Supply current run links.")
            if response.status != 200:
                raise ValueError(f"GitHub request failed (HTTP {response.status}).")
            self.exhausted = response.getheader("X-RateLimit-Remaining") == "0"
            length = response.length
            if length is not None and length > limit:
                raise ValueError(too_large)
            data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError(too_large)
        if length is not None and len(data) != length:
            raise ValueError("GitHub returned a truncated response.")
        self.remaining -= len(data)
        try:
            result = json.loads(data.decode("utf-8"))
        except (ValueError, RecursionError):
            raise ValueError("GitHub returned invalid JSON.") from None
        if isinstance(result, dict):
            return result
        raise ValueError("GitHub returned an unexpected response.")


def _workflow(api: _API, repo: str, run_id: int) -> int:
    run = api.get(f"/repos/{repo}/actions/runs/{run_id}?exclude_pull_requests=true")
    source = run.get("repository")
    if source is not None and (
        not isinstance(source, dict) or source.get("private") is not False
        or not isinstance(source.get("full_name"), str) or source["full_name"].lower() != repo
    ):
        raise ValueError("expected both runs in the requested public repository.")
    workflow = run.get("workflow_id")
    if type(run.get("id")) is not int or run["id"] != run_id:
        raise ValueError("GitHub returned a different run ID.")
    if type(workflow) is not int or workflow < 1:
        raise ValueError("GitHub returned an invalid workflow ID.")
    if run.get("status") != "completed":
        raise ValueError("both workflow runs must be completed.")
    return workflow


def _jobs(api: _API, path: str, run_id: int) -> list[Job]:
    """Count pages locally. Never follow URLs from response headers or bodies."""
    rows: list[dict] = []
    expected = None
    while expected is None or len(rows) < expected:
        page = len(rows) // _PAGE + 1
        data = api.get(f"{path}/{run_id}/jobs?filter=all&per_page={_PAGE}&page={page}")
        count, jobs = data.get("total_count"), data.get("jobs")
        if type(count) is not int or count < 1 or not isinstance(jobs, list):
            raise ValueError("GitHub returned invalid or empty workflow jobs.")
        if count > _MAX_JOBS:
            raise ValueError(f"more than {_MAX_JOBS} jobs in one run. Use local exports.")
        if expected is not None and count != expected:
            raise ValueError("GitHub job count changed during pagination. Try again later.")
        expected = count
        if len(jobs) != min(_PAGE, expected - len(rows)):
            raise ValueError("GitHub returned an incomplete or inconsistent jobs page.")
        for job in jobs:
            if (
                not isinstance(job, dict) or job.get("run_id") != run_id
                or type(job.get("id")) is not int or job.get("status") != "completed"
            ):
                raise ValueError("expected completed jobs with IDs from the requested run.")
        rows.extend(jobs)
    # The shared parser also checks for repeated job IDs across pages.
    return parse_jobs({"jobs": rows, "total_count": expected})


def compare_inputs(before_url: str, after_url: str) -> tuple[list[Job], list[Job]]:
    """Validate both links before opening a connection. Preserve input order."""
    repo, before = _link(before_url)
    other, after = _link(after_url)
    if repo != other or before == after:
        raise ValueError("choose two different runs from the same GitHub repository.")
    path = f"/repos/{repo}/actions/runs"
    try:
        with closing(HTTPSConnection("api.github.com", timeout=15)) as connection:
            api = _API(connection)
            if _workflow(api, repo, before) != _workflow(api, repo, after):
                raise ValueError("both runs must belong to the same GitHub Actions workflow.")
            return _jobs(api, path, before), _jobs(api, path, after)
    except (OSError, HTTPException):
        raise ValueError("could not reach GitHub. Check connectivity or use local exports.") from None
