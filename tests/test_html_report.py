"""Offline HTML report contracts."""

import unittest
from html.parser import HTMLParser

from stepdelta.html_report import render_html


def comparison():
    baseline = dict(jobs=1, timed=1, job_seconds=90, span=90, reruns=None, failed=0)
    current = dict(jobs=1, timed=1, job_seconds=120, span=120, reruns=0, failed=1)
    job = dict(
        kind="job", job="Build", name="Build", before=90, after=120, delta=30,
        status="matched", before_result="success", after_result="failure", flagged=True,
    )
    steps = [
        dict(job, kind="step", name="Install", before=30, after=20, delta=-10, flagged=False),
        dict(job, kind="step", name="Compile", before=60, after=100, delta=40),
    ]
    return dict(baseline=baseline, current=current, rows=[job, *steps], warnings=[])


class OfflineCheck(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag in {"script", "iframe", "link", "img", "object", "embed", "form"}:
            raise AssertionError(f"Unexpected element {tag}")
        for key, value in attrs:
            if key.startswith("on") or (key in {"src", "href"} and not value.startswith("#")):
                raise AssertionError(f"Unexpected attribute {key}")


class HtmlReportTests(unittest.TestCase):
    def test_submillisecond_attempts_are_escaped_once(self):
        data = comparison()
        data["current"]["earlier_attempts"] = [
            dict(name="Compile", attempt=1, seconds=0.0003, result="failure",
                 final_result="success")
        ]
        page = render_html(data)
        self.assertIn("&lt;1ms", page)
        self.assertNotIn("&amp;lt;1ms", page)

    def test_report_contains_both_totals_and_sorted_changes(self):
        data = comparison()
        page = render_html(data)
        self.assertIn("Elapsed span", page)
        self.assertIn("Summed job time", page)
        self.assertIn("Flagged", page)
        self.assertIn("failure", page)
        self.assertIn("+40s", page)
        self.assertIn("−10s", page)
        self.assertLess(page.index("Compile"), page.index("Install"))
        self.assertEqual(data["rows"][1]["name"], "Install")
        self.assertIn("width:75.000%", page)

    def test_untrusted_repository_content_is_text(self):
        data = comparison()
        payload = '<img src="x" onerror="alert()"> & </style><script>1</script>\u202e'
        data["warnings"] = [payload]
        data["rows"][1].update(job=payload, name=payload, before_result=payload)
        page = render_html(data)
        OfflineCheck().feed(page)
        self.assertEqual(page.count("&lt;img"), 4)
        self.assertNotIn("\u202e", page)
        self.assertIn("default-src 'none'", page)

    def test_missing_times_new_jobs_and_zero_duration(self):
        data = comparison()
        data["baseline"].update(span=None, job_seconds=None)
        data["rows"] = [
            dict(data["rows"][0], status=status, before=None, after=0, delta=None)
            for status in ("added", "removed")
        ]
        page = render_html(data)
        self.assertIn("Added", page)
        self.assertIn("Removed", page)
        self.assertIn("width:0.000%", page)
        self.assertNotIn("None", page)
        self.assertNotIn('href="#steps"', page)

    def test_empty_comparison(self):
        data = comparison()
        data["rows"] = []
        self.assertIn("No jobs or steps", render_html(data))


if __name__ == "__main__":
    unittest.main()
