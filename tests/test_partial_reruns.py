"""Synthetic job histories with independently calculated totals."""
import unittest

from stepdelta.compare import compare
from stepdelta.html_report import render_html
from stepdelta.parse import parse_jobs
from stepdelta.report import render_table


def stamp(second):
    return f"2026-01-01T00:00:{second:02d}Z"


def row(job_id, attempt, *, start=2, end=12, created=1, name="build", runner=7):
    return dict(id=job_id, run_id=1, run_attempt=attempt, name=name, runner_id=runner,
                created_at=stamp(created), started_at=stamp(start), completed_at=stamp(end),
                conclusion="success", steps=[dict(name="compile", conclusion="success",
                                                 started_at=stamp(start), completed_at=stamp(end))])


class PartialRerunTests(unittest.TestCase):
    def test_repeated_name_does_not_hide_a_literal_suffix(self):
        original = [row(1, 1), row(2, 1), row(3, 1, name="build [1]")]
        changed = [*original[:2], row(3, 1, name="build [1]", end=39)]
        report = compare(parse_jobs(original), parse_jobs(changed))
        jobs = [r for r in report["rows"] if r["kind"] == "job"]
        self.assertEqual(len({r["name"] for r in jobs}), 3)
        self.assertEqual([r["name"] for r in jobs if r["flagged"]], ["build [1]"])

    def test_repeated_copy_and_real_rerun_in_shuffled_pages(self):
        first = row(1, 1)
        copied = row(2, 2, created=15)
        retried = row(3, 3, created=24, start=25, end=45)
        copied_again = dict(retried, id=4, run_attempt=4, created_at=stamp(49))
        pages = [{"total_count": 4, "jobs": rows} for rows in
                 ([copied_again, first], [retried, copied])]
        report = compare(parse_jobs([first]), parse_jobs(pages))
        side = report["current"]
        self.assertEqual((side["jobs"], side["reruns"], side["carried_over"]), (2, 1, 2))
        self.assertEqual((side["job_seconds"], side["carried_seconds"]), (30, 30))
        self.assertEqual([j["attempt"] for j in side["earlier_attempts"]], [1])
        self.assertTrue(all(r["flagged"] for r in report["rows"]))

    def test_later_copies_are_removed_before_resolving_repeated_names(self):
        first = row(1, 1)
        other = row(2, 1, runner=8)
        copied = [row(3, 2, created=20), row(4, 2, runner=8, created=20)]
        report = compare(parse_jobs([first]), parse_jobs([first, other, *copied]))
        side = report["current"]
        self.assertEqual((side["jobs"], side["job_seconds"], side["reruns"]), (2, 20, 0))
        self.assertTrue(all(r["ambiguous"] for r in report["rows"]))
        self.assertIn("Uncertain match", render_html(report))

    def test_missing_or_conflicting_evidence_keeps_time_and_warns(self):
        first = row(1, 1)
        for change in ({"created_at": stamp(12)}, {"created_at": None}, {"runner_id": 9},
                       {"runner_id": 0}, {"runner_id": None}, {"steps": []}, {"run_id": None},
                       {"conclusion": "failure"}, {"id": None}, {"completed_at": stamp(15)}):
            with self.subTest(change=change):
                suspect = dict(row(2, 2, created=25), **change)
                current = parse_jobs([first, suspect])
                report = compare(parse_jobs([row(1, 1, end=3)]), current, seconds=0, percent=0)
                self.assertEqual(report["current"]["carried_over"], 0)
                self.assertEqual(report["current"]["job_seconds"], sum(j.seconds for j in current))
                self.assertIsNone(report["current"]["reruns"])
                self.assertTrue(all(r["ambiguous"] and not r["flagged"] for r in report["rows"]))
                self.assertIn("may count work twice", render_table(report))

    def test_independent_jobs_and_steps_can_still_trigger_checks(self):
        old = row(1, 1)
        new = row(2, 1, end=42)
        old["steps"] *= 2
        new["steps"] *= 2
        # One unique slow step remains actionable beside two repeated labels.
        for job in (old, new):
            job["steps"].append(dict(job["steps"][0], name="test"))
        report = compare(parse_jobs([old]), parse_jobs([new]))
        self.assertEqual([r["name"] for r in report["rows"] if r["flagged"]], ["build", "test"])
        self.assertEqual(sum(r["ambiguous"] for r in report["rows"]), 2)

    def test_skipped_then_run_does_not_charge_a_retry(self):
        skipped = dict(row(1, 1), conclusion="skipped", steps=[])
        current = parse_jobs([skipped, row(2, 2, created=20, start=21, end=35)])
        side = compare(parse_jobs([skipped]), current)["current"]
        self.assertEqual((side["timed"], side["job_seconds"], side["reruns"]), (1, 14, 0))

    def test_same_runner_with_new_timing_is_a_real_retry(self):
        original = row(1, 1)
        retry = row(2, 2, start=20, end=30, created=19)
        side = compare(parse_jobs([original]), parse_jobs([original, retry]))["current"]
        self.assertEqual((side["jobs"], side["carried_over"], side["reruns"]), (2, 0, 1))
        self.assertEqual(side["job_seconds"], 20)
