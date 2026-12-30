"""Check start intervals with synthetic jobs and two trimmed public runs."""
import html
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from stepdelta.__main__ import main
from stepdelta.compare import compare
from stepdelta.parse import parse_jobs


def stamp(second):
    return f"2025-06-01T00:00:{second:02d}Z"


def job(name, created, start, end, **changes):
    record = dict(name=name, status="completed", conclusion="success", run_attempt=1,
                  runner_id=1, steps=[], created_at=stamp(created),
                  started_at=stamp(start), completed_at=stamp(end))
    return {**record, **changes}


def pending(name):
    return job(name, 7, 7, 24, runner_id=0, conclusion="cancelled")


def event(name, attempt, seconds):
    return dict(name=name, attempt=attempt, seconds=seconds)


class StartDelayTests(unittest.TestCase):
    def test_queue_examples_separate_start_delay_from_unassigned_cancellation(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        output = io.StringIO()
        with redirect_stdout(output):
            status = main([str(examples / "queue-before.json"),
                           str(examples / "queue-after.json"), "--check", "-f", "json"])
        self.assertEqual(status, 0)
        report = json.loads(output.getvalue())
        before, after = report["baseline"], report["current"]
        self.assertEqual((before["span"], after["span"]), (315, 901))
        self.assertEqual((before["job_seconds"], after["job_seconds"]), (95, 92))
        self.assertEqual((before["timed"], after["timed"]), (5, 4))
        mac = "Python 3.14 on macos-latest"
        self.assertEqual(before["start_delays"][0], event(mac, 1, 302))
        self.assertEqual(after["unassigned_cancellations"], [event(mac, 1, 901)])
        self.assertNotIn(mac, [item["name"] for item in after["start_delays"]])
        row = next(row for row in report["rows"] if row["name"] == mac)
        self.assertEqual((row["before"], row["after"], row["delta"]), (15, None, None))

    def test_unassigned_cancellation_keeps_the_span_and_the_matched_job(self):
        before = parse_jobs([job("Build", 0, 2, 12)])
        for extra in ({}, {"runner_name": ""}, {"runner_name": None}):
            with self.subTest(extra=extra):
                report = compare(before, parse_jobs([{**pending("Build"), **extra}]))
                side = report["current"]
                self.assertEqual((side["jobs"], side["timed"], side["cancelled"]), (1, 0, 1))
                self.assertEqual(side["span"], 17)
                self.assertIsNone(side["job_seconds"])
                self.assertEqual(side["unassigned_cancellations"], [event("Build", 1, 17)])
                self.assertEqual(side["start_delays"], [])
                row, = report["rows"]
                self.assertEqual((row["status"], row["before"]), ("matched", 10))
                self.assertIsNone(row["after"])
                self.assertIsNone(row["delta"])
                self.assertFalse(row["flagged"])

    def test_missing_or_contradictory_evidence_preserves_observed_time(self):
        base = pending("Build")
        cases = [
            {k: v for k, v in base.items() if k != field}
            for field in ("runner_id", "steps", "status", "created_at", "conclusion")
        ]
        cases.extend(dict(base, **change) for change in (
            {"runner_id": None}, {"runner_id": 2}, {"runner_name": "assigned"},
            {"steps": None}, {"steps": [{"name": "Prepare"}]},
            {"status": "in_progress"}, {"conclusion": "success"}, {"created_at": stamp(6)},
        ))
        cases.append(dict(name="CLI", startedAt=stamp(7), completedAt=stamp(24),
                          conclusion="cancelled"))
        for case in cases:
            with self.subTest(case=case):
                jobs = parse_jobs([case])
                side = compare(jobs, jobs)["baseline"]
                self.assertEqual((side["timed"], side["job_seconds"]), (1, 17))
                self.assertEqual(side["unassigned_cancellations"], [])
                if not case.get("runner_id"):
                    self.assertEqual(side["start_delays"], [])

    def test_retry_preserves_cancelled_attempt_but_counts_only_final_outcome(self):
        first = pending("Test")
        retry = job("Test", 25, 28, 39, run_attempt=2)
        report = compare(parse_jobs([first]), parse_jobs([retry, first]))
        side = report["current"]
        self.assertEqual((report["baseline"]["cancelled"], side["cancelled"]), (1, 0))
        self.assertEqual((side["jobs"], side["timed"], side["job_seconds"]), (2, 1, 11))
        self.assertEqual(side["span"], 32)
        self.assertEqual(side["unassigned_cancellations"], [event("Test", 1, 17)])
        self.assertEqual(side["start_delays"], [event("Test", 2, 3)])
        self.assertIsNone(side["earlier_attempts"][0]["seconds"])
        self.assertEqual(report["rows"][0]["after"], 11)
        self.assertIsNone(report["rows"][0]["delta"])

    def test_delays_cover_real_attempts_only_in_descending_order(self):
        first = job("Compile", 2, 4, 8, id=1, run_id=1)
        carried = dict(first, id=2, run_attempt=2, created_at=stamp(9))
        retry = job("Compile", 10, 25, 33, id=3, run_id=1, run_attempt=3)
        jobs = parse_jobs([
            carried, first, retry,
            job("Immediate", 9, 9, 15),
            job("Stopped", 1, 7, 14, conclusion="cancelled"),
            job("Skipped", 1, 5, 9, conclusion="skipped"),
            job("Unfinished", 2, 9, 15, completed_at=None),
            job("Missing", 3, 4, 8, created_at=None),
            job("Inconsistent", 7, 5, 9),
            dict(pending("Incomplete"), completed_at=None),
        ])
        side = compare(parse_jobs([first]), jobs)["current"]
        self.assertEqual(side["carried_over"], 1)
        self.assertEqual(side["unassigned_cancellations"], [])
        self.assertEqual(side["start_delays"], [
            event("Compile", 3, 15), event("Stopped", 1, 6),
            event("Compile", 1, 2), event("Immediate", 1, 0),
        ])

    def test_reports_show_waits_but_only_execution_can_trigger_check(self):
        def build(start, step_seconds):
            step = dict(name="Assemble", conclusion="success", started_at=stamp(start),
                        completed_at=stamp(start + step_seconds))
            return job("Package", 0, start, start + 20, steps=[step])

        with TemporaryDirectory() as tmp:
            before = Path(tmp) / "before.json"
            after = Path(tmp) / "after.json"
            before.write_text(json.dumps([build(2, 4)]), encoding="utf-8")

            def run(fmt, step_seconds, expected_status):
                after.write_text(json.dumps([build(29, step_seconds), pending("Docs")]),
                                 encoding="utf-8")
                output = io.StringIO()
                with redirect_stdout(output):
                    status = main([str(before), str(after), "--check", "-f", fmt])
                self.assertEqual(status, expected_status)
                return output.getvalue()

            for fmt in ("text", "markdown", "html"):
                with self.subTest(fmt=fmt):
                    result = html.unescape(run(fmt, 4, 0))
                    self.assertIn("29s", result)
                    self.assertIn("17s", result)
            data = json.loads(run("json", 16, 1))
            self.assertEqual(data["current"]["start_delays"], [event("Package", 1, 29)])
            self.assertEqual(data["current"]["unassigned_cancellations"], [event("Docs", 1, 17)])
            self.assertEqual([r["name"] for r in data["rows"] if r["flagged"]], ["Assemble"])
