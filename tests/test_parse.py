import unittest
from dataclasses import FrozenInstanceError
from datetime import datetime, timezone

from stepdelta.parse import parse_jobs


class ParseJobsTests(unittest.TestCase):
    def test_detect_repeated_job_ids_in_flat_and_paginated_exports(self):
        for key in ("databaseId", "id"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "job ID"):
                parse_jobs([{"name": "one", key: 13}, {"name": "two", key: 13}])
        pages = [{"jobs": [{"id": 1, "name": "a"}]},
                 {"jobs": [{"id": 1, "name": "b", "run_attempt": 2}]}]
        with self.assertRaisesRegex(ValueError, "job ID"):
            parse_jobs(pages)

    def test_optional_identity_fields_are_validated(self):
        for field, value in (("id", False), ("databaseId", "4"), ("id", 0),
                             ("runner_id", True), ("runner_id", -1), ("created_at", "today")):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                parse_jobs([{"name": "test", field: value}])
        first, second = parse_jobs([{"name": "a", "run_id": 12, "runner_id": 0},
                                    {"name": "b", "runner_id": None}])
        self.assertEqual(first.run_id, 12)
        self.assertIsNone(second.run_id)

    def test_cli_export_normalizes_offsets_and_keeps_real_zero(self):
        start = "2026-04-03T01:00:00+01:00"
        end = "2026-04-03T00:00:12.25Z"
        job, = parse_jobs({"jobs": [{
            "name": "build", "startedAt": start, "completedAt": end,
            "conclusion": "success", "steps": [
                {"name": "checkout", "startedAt": start, "completedAt": start},
                {"name": "test", "startedAt": start, "completedAt": end},
            ],
        }]})
        self.assertEqual(job.start, datetime(2026, 4, 3, tzinfo=timezone.utc))
        self.assertIs(job.end.tzinfo, timezone.utc)
        self.assertEqual(job.seconds, 12.25)
        self.assertIsNone(job.attempt)
        self.assertIsInstance(job.steps, tuple)
        self.assertEqual([s.seconds for s in job.steps], [0, 12.25])
        with self.assertRaises(FrozenInstanceError):
            job.steps[0].name = "changed"

    def test_rest_pages_preserve_attempts_and_repeated_names(self):
        job = {
            "name": "build", "run_id": 123, "run_attempt": 1,
            "started_at": "2026-04-03T00:00:00Z",
            "completed_at": "2026-04-03T00:01:00Z",
            "steps": [{"name": "test"}, {"name": "test"}],
        }
        retry = dict(job, run_attempt=2)
        pages = [{"total_count": 2, "jobs": [row]} for row in [job, retry]]
        parsed = parse_jobs(pages)
        self.assertEqual(parsed, parse_jobs([job, retry]))
        self.assertEqual([j.attempt for j in parsed], [1, 2])
        self.assertEqual(parsed[1].seconds, 60)
        self.assertEqual(len(parsed[0].steps), 2)

    def test_missing_times_skips_and_unfinished_jobs(self):
        start = "2026-04-03T00:00:00Z"
        obj = {
            "name": "test", "startedAt": start, "completedAt": "0001-01-01T00:00:00Z",
            "status": "in_progress", "conclusion": "", "steps": [
                {"name": "later", "startedAt": None, "completedAt": ""},
                {"name": "skip", "startedAt": start, "completedAt": start,
                 "conclusion": "skipped"},
            ],
        }
        job, = parse_jobs([obj])
        self.assertEqual(job.conclusion, "in_progress")
        self.assertIsNone(job.end)
        self.assertIsNone(job.seconds)
        self.assertIsNone(job.steps[0].seconds)
        self.assertIsNone(job.steps[1].seconds)

    def test_empty_export_and_missing_steps(self):
        self.assertEqual(parse_jobs({"total_count": 0, "jobs": []}), [])
        first, second = parse_jobs([{"name": "a"}, {"name": "b", "steps": None}])
        self.assertEqual(first.conclusion, "unknown")
        self.assertEqual(first.steps, ())
        self.assertEqual(second.steps, ())

    def test_incomplete_pages_and_mixed_runs(self):
        with self.assertRaisesRegex(ValueError, "1 of 2 jobs"):
            parse_jobs({"jobs": [{"name": "a"}], "total_count": 2})
        with self.assertRaisesRegex(ValueError, "run_id"):
            parse_jobs([{"name": "a", "run_id": 4}, {"name": "b", "run_id": 5}])

    def test_bad_shapes(self):
        for data in (
            None, {}, 1, {"jobs": None}, {"jobs": [], "total_count": False},
            [{"jobs": []}, {"name": "nested"}], [None], [{"name": "   "}],
            [{"name": "a", "steps": {}}], [{"name": "a", "steps": [3]}],
            [{"name": "a", "run_attempt": True}], [{"name": "a", "run_attempt": 0}],
            [{"name": "a", "status": []}], [{"name": "a", "conclusion": 1}],
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                parse_jobs(data)

    def test_reject_invalid_timestamps(self):
        for value in (23, "yesterday", "2026-02-30T00:00:00Z", "2026-02-02T00:00:00"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "started_at"):
                parse_jobs([{"name": "x", "startedAt": value}])

    def test_reject_reversed_step_with_context(self):
        with self.assertRaisesRegex(ValueError, r"jobs\[0\].steps\[0\] ends before"):
            parse_jobs([{"name": "a", "steps": [{
                "name": "broken",
                "started_at": "2026-04-03T00:05:00Z",
                "completed_at": "2026-04-03T00:04:00Z",
            }]}])
