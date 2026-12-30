"""Run the CLI as an external consumer would."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ["examples/before.json", "examples/after.json"]


def cli(*args, stdin=""):
    return subprocess.run([sys.executable, "-B", "-m", "stepdelta", *args], cwd=ROOT,
                          input=stdin, capture_output=True, encoding="utf-8",
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})


class CliTests(unittest.TestCase):
    def test_demo_and_output_formats(self):
        for form, snippet in [("text", "+30s"), ("markdown", "/ Install |"),
                              ("html", "Workflow comparison"), ("json", '"job_seconds"')]:
            with self.subTest(form=form):
                proc = cli(*DEMO, "-f", form)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn(snippet, proc.stdout)
                self.assertEqual(proc.stderr, "")

    def test_thresholds_and_check(self):
        proc = cli(*DEMO, "--check", "-f", "json")
        self.assertEqual(proc.returncode, 1)
        result = json.loads(proc.stdout)
        self.assertEqual([r["name"] for r in result["rows"] if r["flagged"]],
                         ["Test (Linux)", "Install"])
        self.assertEqual(result["current"]["job_seconds"], 205)
        self.assertEqual(cli(*DEMO, "--seconds", "31", "--check").returncode, 0)

    def test_stdin(self):
        data = (ROOT / DEMO[1]).read_text(encoding="utf-8")
        proc = cli(DEMO[0], "-", stdin=data)
        self.assertEqual(proc.stdout, cli(*DEMO).stdout)
        self.assertEqual(proc.returncode, 0)

    def test_malformed_input(self):
        for args in [("-", "-"), ("-", DEMO[0]), ("missing-file", DEMO[0]),
                     (*DEMO, "--seconds", "inf"), (*DEMO, "--percent", "-1")]:
            with self.subTest(args=args):
                proc = cli(*args, stdin="not json")
                self.assertEqual(proc.returncode, 2)
                self.assertNotIn("Traceback", proc.stderr)
                self.assertEqual(proc.stdout, "")
