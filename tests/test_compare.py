"""Test comparisons against hand-computed timings."""
import unittest
from datetime import datetime, timedelta, timezone

from stepdelta.compare import compare
from stepdelta.parse import Job, Step
from stepdelta.report import render_table


EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


def job(name, seconds, start=0, result="success", attempt=1, steps=()):
    begin = EPOCH + timedelta(seconds=start)
    end = None if seconds is None else begin + timedelta(seconds=seconds)
    return Job(name, begin, end, result, attempt, tuple(steps))


class ComparisonTests(unittest.TestCase):
    def test_overlap_is_counted_only_in_job_time(self):
        sample = [job("a", 70), job("b", 40, start=40)]
        side = compare(sample, sample)["current"]
        self.assertEqual(side["span"], 80)
        self.assertEqual(side["job_seconds"], 110)

    def test_reruns_use_last_attempt_in_rows_but_all_attempts_in_totals(self):
        jobs = [job("a", 9, start=40, attempt=2), job("a", 12, result="failure")]
        result = compare([job("a", 10)], jobs)
        self.assertEqual(len(result["rows"]), 1)
        self.assertEqual(result["rows"][0]["delta"], -1)
        side = result["current"]
        self.assertEqual((side["reruns"], side["failed"], side["span"], side["job_seconds"]),
                         (1, 0, 49, 21))
        self.assertEqual(side["earlier_attempts"][0]["seconds"], 12)
        self.assertIn("failure → success", render_table(result))

    def test_latest_only_does_not_imply_no_reruns(self):
        result = compare([job("a", 10)], [job("a", 11, attempt=2)])
        self.assertIsNone(result["current"]["reruns"])
        self.assertTrue(any("filter=all" in note for note in result["warnings"]))

    def test_pair_by_name_and_occurrence(self):
        x = Step("test", EPOCH, EPOCH + timedelta(seconds=2), "success")
        y = Step("test", EPOCH, EPOCH + timedelta(seconds=3), "success")
        old = [job("x", 6, steps=(x, y)), job("z", 10)]
        new = [job("z", 5), job("x", 6, steps=(y, x))]
        report = compare(old, new)
        self.assertEqual([r["delta"] for r in report["rows"]], [0, 1, -1, -5])
        self.assertTrue(any("repeated step" in note for note in report["warnings"]))

    def test_missing_skipped_added_removed_and_failed(self):
        old = [job("a", 0), job("b", 10), job("c", 1)]
        new = [job("a", None, result="in_progress"), job("b", 30, result="failure"),
               job("d", 0, result="skipped")]
        report = compare(old, new)
        self.assertFalse(any(row["flagged"] for row in report["rows"]))
        self.assertEqual(report["current"]["timed"], 1)
        self.assertEqual(report["current"]["failed"], 1)
        self.assertEqual([r["status"] for r in report["rows"]],
                         ["matched", "matched", "removed", "added"])
        self.assertEqual([r["delta"] for r in report["rows"]], [None, 20, None, None])

    def test_both_thresholds_and_zero(self):
        for old, new, expected in [(50, 60, True), (51, 61, False), (10, 19, False),
                                    (0, 10, True), (20, 20, False), (90, 20, False)]:
            with self.subTest(old=old, new=new):
                row = compare([job("x", old)], [job("x", new)])["rows"][0]
                self.assertIs(row["flagged"], expected)

    def test_ambiguous_or_invalid_input(self):
        jobs = [job("x", 3), job("x", 4), job("x", 2, attempt=2)]
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            compare(jobs[:1], jobs)
        with self.assertRaisesRegex(ValueError, "no jobs"):
            compare(jobs[:1], [])
        with self.assertRaisesRegex(ValueError, "finite"):
            compare(jobs[:1], jobs[:1], seconds=float("nan"))

    def test_terminal_and_markdown_labels(self):
        bad = "a | b\n\x1b[1m<tag> @person"
        data = compare([job(bad, 4)], [job(bad, 10)])
        for markdown in (True, False):
            rendered = render_table(data, markdown=markdown)
            self.assertNotIn("\x1b", rendered)
            self.assertNotIn("b\n", rendered)
        self.assertIn("&#124;", render_table(data, markdown=True))
        self.assertNotIn("<tag>", render_table(data, markdown=True))

    def test_no_attempt_marker_or_measurable_duration(self):
        sample = [job("a", None, attempt=None)]
        side = compare(sample, sample)["current"]
        for metric in ("reruns", "span", "job_seconds"):
            self.assertIsNone(side[metric])
