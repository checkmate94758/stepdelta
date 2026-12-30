"""Exercise the public reader against in-memory HTTP responses only."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.client import BadStatusLine, HTTPResponse
from unittest.mock import Mock, patch

from stepdelta.__main__ import main
from stepdelta.compare import compare
from stepdelta.public import compare_inputs

URL = "https://github.com/example-org/demo.pkg/actions/runs/"
BASE = "/repos/example-org/demo.pkg/actions/runs/"
SECRET = "never-repeat-this-value"


def response(value, status=200, headers=""):
    body = value if isinstance(value, bytes) else json.dumps(value).encode()
    head = f"HTTP/1.1 {status} Response\r\n{headers}\r\n".encode()
    socket = Mock()
    socket.makefile.return_value = io.BytesIO(head + body)
    reply = HTTPResponse(socket)
    reply.begin()
    return reply


def run(run_id, **changes):
    return {"id": run_id, "workflow_id": 7, "status": "completed",
            "repository": {"full_name": "Example-Org/Demo.pkg", "private": False}, **changes}


def job(run_id, job_id=1, **changes):
    return {
        "run_id": run_id, "id": job_id, "name": "build", "status": "completed",
        "run_attempt": 1, "runner_id": 5, "conclusion": "success",
        "created_at": "2026-01-01T00:00:00Z", "started_at": "2026-01-01T00:00:01Z",
        "completed_at": "2026-01-01T00:00:11Z", "steps": [{"name": "test"}], **changes,
    }


def page(*jobs, count=None):
    return {"total_count": len(jobs) if count is None else count, "jobs": list(jobs)}


class PublicTests(unittest.TestCase):
    def setUp(self):
        network = patch("stepdelta.public.HTTPSConnection")
        self.connect = network.start()
        self.addCleanup(network.stop)
        self.connection = self.connect.return_value

    def fetch(self, *replies):
        self.connection.reset_mock()
        self.connection.getresponse.side_effect = replies
        return compare_inputs(URL + "12/", URL.replace("example-org", "EXAMPLE-ORG") + "13")

    def fails(self, message, *replies):
        with self.assertRaisesRegex(ValueError, message) as error:
            self.fetch(*replies)
        self.assertNotIn(SECRET, str(error.exception))
        self.assertNotIn("example-org", str(error.exception))
        self.connection.close.assert_called_once()

    def test_preflight_rejects_both_invalid_positions_without_connecting(self):
        valid = URL + "12"
        other = URL + "13"
        for invalid in (
            valid, valid + "/", other + "?token=" + SECRET, other + "#fragment",
            other + "/attempts/2", other + "/job/9", other + "//", other + "\n",
            " " + other, other.replace("https:", "http:"), other.replace("com/", "com:443/"),
            other.replace("github.com", "github.com.example"), other.replace("github", "u@github"),
            other.replace("demo.pkg", ".."), other.replace("demo.pkg", "demo%2fpkg"),
            other.replace("demo.pkg", "other"), other.replace("example-org", "different"),
            other.replace("example-org", "-bad"), URL + "0", URL + "012", URL + "１２",
            URL + "9" * 50, "local.json", "-",
        ):
            for first, second in ((valid, invalid), (invalid, valid)):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError) as error:
                    compare_inputs(first, second)
                self.assertNotIn(invalid, str(error.exception))
        self.connect.assert_not_called()

    def test_cli_requires_explicit_opt_in_and_does_not_echo_inputs(self):
        for args in ([URL + "12", URL + "13"], ["--pub", URL + "12", URL + "13"],
                     ["--public", URL + "12", URL + "13?token=" + SECRET]):
            errors = io.StringIO()
            with redirect_stderr(errors), self.assertRaises(SystemExit) as failure:
                main(args)
            self.assertEqual(failure.exception.code, 2)
            self.assertNotIn(SECRET, errors.getvalue())
            self.assertNotIn(URL, errors.getvalue())
        self.connect.assert_not_called()
        self.connection.getresponse.side_effect = [
            response(run(12)), response(run(13)), response(page(job(12))),
            response(page(job(13, completed_at="2026-01-01T00:00:41Z"))),
        ]
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["--public", URL + "12", URL + "13", "--check", "-f", "json"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue())["current"]["job_seconds"], 40)
        self.assertNotIn(URL, output.getvalue())

    def test_bounded_pagination_and_no_credentials_or_external_links(self):
        first = page(*(job(12, n) for n in range(1, 101)), count=101)
        with patch.dict("os.environ", {"GH_TOKEN": SECRET, "GITHUB_TOKEN": SECRET}):
            old, new = self.fetch(
                response(run(12)), response(run(13)),
                response(first, headers='Link: <https://example.invalid/>; rel="next"\r\n'),
                response(page(job(12, 101), count=101)), response(page(job(13))),
            )
        self.assertEqual([j.job_id for j in old], list(range(1, 102)))
        self.assertEqual([j.run_id for j in new], [13])
        self.connect.assert_called_once_with("api.github.com", timeout=15)
        calls = self.connection.request.call_args_list
        paths = ["12?exclude_pull_requests=true", "13?exclude_pull_requests=true",
                 "12/jobs?filter=all&per_page=100&page=1", "12/jobs?filter=all&per_page=100&page=2",
                 "13/jobs?filter=all&per_page=100&page=1"]
        self.assertEqual([c.args for c in calls], [("GET", BASE + p) for p in paths])
        for call in calls:
            self.assertEqual(set(call.kwargs["headers"]),
                             {"User-Agent", "Accept", "X-GitHub-Api-Version"})
            self.assertNotIn(SECRET, str(call))

    def test_partial_rerun_records_reach_the_shared_comparison(self):
        copied = job(13, 2, run_attempt=2, created_at="2026-01-01T00:00:20Z")
        old, new = self.fetch(response(run(12)), response(run(13)),
                              response(page(job(12))), response(page(job(13), copied)))
        self.assertEqual([j.attempt for j in new], [1, 2])
        current = compare(old, new)["current"]
        self.assertEqual((current["carried_over"], current["job_seconds"]), (1, 10))

    def test_validate_completed_run_ids_and_workflow_before_reading_jobs(self):
        for bad in (run(20), run(13, status="in_progress"), run(13, workflow_id=8),
                    run(13, workflow_id=None), run(13, workflow_id=True)):
            with self.subTest(bad=bad):
                self.fails("workflow|run ID", response(run(12)), response(bad))
                self.assertEqual(self.connection.request.call_count, 2)

    def test_reject_nonpublic_or_unrelated_repository_metadata(self):
        for repo in ({"full_name": "example-org/demo.pkg", "private": True},
                     {"full_name": SECRET, "private": False}, {}):
            self.fails("public repository", response(run(12, repository=repo)))
            self.assertEqual(self.connection.request.call_count, 1)

    def test_bad_job_data_stops_the_comparison(self):
        for bad in (page(), page(job(12), count=2501), page(job(12), count=True),
                    page(job(12), count=101), page(job(12), job(12), count=1),
                    page(job(20)), page(job(12, status="queued")), page(job(12, id=None)),
                    page(job(12, started_at=SECRET)), {"jobs": []}, {"total_count": 1, "jobs": 0}):
            with self.subTest(bad=bad):
                self.fails("jobs|job|page", response(run(12)), response(run(13)), response(bad))

    def test_pagination_must_cover_every_job_exactly_once(self):
        first = page(*(job(12, n) for n in range(1, 101)), count=101)
        for second, message in ((page(job(12, 1), count=101), "repeats"),
                                (page(job(12, 101), count=102), "changed"),
                                (page(count=101), "incomplete")):
            self.fails(message, response(run(12)), response(run(13)),
                       response(first), response(second))

    def test_redirects_errors_and_rate_limits_do_not_leak_or_retry(self):
        for status, message in ((301, "redirect"), (404, "publicly"), (403, "rate"),
                                (429, "rate"), (500, "HTTP 500")):
            self.fails(message, response({"message": SECRET}, status,
                                         f"Location: https://example.invalid/{SECRET}\r\n"))
            self.assertEqual(self.connection.request.call_count, 1)
        self.fails("rate", response(run(12), headers="X-RateLimit-Remaining: 0\r\n"))
        self.assertEqual(self.connection.request.call_count, 1)
        for bad in (TimeoutError(SECRET), BadStatusLine(SECRET)):
            self.fails("reach GitHub", bad)

    def test_response_size_shape_and_cumulative_limits(self):
        self.fails("invalid JSON", response(SECRET.encode()))
        self.fails("unexpected", response([SECRET]))
        self.fails("truncated", response({}, headers="Content-Length: 40\r\n"))
        with patch("stepdelta.public._MAX_RESPONSE", 32):
            self.fails("limits", response(b"x" * 33))
            self.fails("limits", response({}, headers="Content-Length: 100\r\n"))
        with patch("stepdelta.public._MAX_TOTAL", len(json.dumps(run(12))) + 1):
            self.fails("limits", response(run(12)), response(run(13)))
