"""Keep local comparisons offline and public links explicit."""
import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from html import unescape
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from stepdelta.__main__ import main
from stepdelta.parse import parse_jobs
from stepdelta.report import _width

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = [str(ROOT / "examples" / name) for name in ("before.json", "after.json")]
LINKS = ["https://github.com/example/project/actions/runs/" + n for n in ("123", "456")]


def run_cli(*args):
    output, err = io.StringIO(), io.StringIO()
    with redirect_stdout(output), redirect_stderr(err):
        try:
            status = main(args)
        except SystemExit as exc:
            status = exc.code
    return status, output.getvalue(), err.getvalue()


class ModeTests(unittest.TestCase):
    def test_network_requires_the_full_public_flag(self):
        with patch("stepdelta.public.compare_inputs") as fetch:
            self.assertEqual(run_cli(*EXAMPLES)[0], 0)
            for args in (LINKS, ["--pub", *LINKS], ["--public", *LINKS, "-f", "unknown"]):
                self.assertEqual(run_cli(*args)[0], 2)
            fetch.assert_not_called()

    def test_public_and_local_comparison_share_reports_thresholds_and_exit_status(self):
        inputs = [parse_jobs(json.loads(Path(p).read_bytes())) for p in EXAMPLES]
        with patch("stepdelta.public.compare_inputs", return_value=inputs) as fetch:
            for fmt in ("text", "html", "json", "markdown"):
                args = ["--check", "-f", fmt]
                local = run_cli(*EXAMPLES, *args)
                self.assertEqual(local[0], 1)
                self.assertEqual(run_cli("--public", *LINKS, *args), local)
                fetch.assert_called_with(*LINKS)
            self.assertEqual(run_cli(*LINKS, "--public", "--check", "--seconds", "31")[0], 0)

    def test_errors_do_not_echo_unknown_arguments_paths_or_job_names(self):
        private = "local-only-value"
        for args in ([private, EXAMPLES[0]], [*EXAMPLES, "-f", private],
                     ["--public", LINKS[0], private], ["--public", private, LINKS[1]]):
            code, out, err = run_cli(*args)
            self.assertEqual((code, out), (2, ""))
            self.assertNotIn(private, err)
        repeated = [{"name": private, "run_attempt": attempt} for attempt in (1, 1, 2)]
        with patch("sys.stdin", io.StringIO(json.dumps(repeated))):
            code, out, err = run_cli("-", EXAMPLES[1])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("ambiguous", err)
        self.assertNotIn(private, err)

    def test_unicode_input_and_output_even_with_a_legacy_default_encoding(self):
        label = "测试 café"
        raw = json.dumps([{"name": label}], ensure_ascii=False).encode("utf-8-sig")
        for fmt in ("text", "html", "markdown"):
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "stepdelta", EXAMPLES[0], "-", "-f", fmt],
                cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "cp1252"},
                input=raw, capture_output=True, timeout=20,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn(label, proc.stdout.decode("utf-8"))
        self.assertEqual(_width("测试"), 4)
        self.assertEqual(_width("cafe\u0301"), 4)

    def test_report_keeps_untrusted_labels_literal(self):
        label = "##[QA] @team 'ok' www.example.invalid #123 https://example.invalid"
        jobs = parse_jobs([{"name": label}])
        with patch("stepdelta.public.compare_inputs", return_value=(jobs, jobs)):
            for fmt in ("text", "markdown", "html", "json"):
                code, out, err = run_cli("--public", *LINKS, "-f", fmt)
                self.assertEqual((code, err), (0, ""))
                self.assertNotIn("##[", out)
                if fmt == "markdown":
                    for token in ("@team", "www.", "https://", "#123"):
                        self.assertNotIn(token, out)
                    self.assertIn(label, unescape(out))
                elif fmt == "json":
                    self.assertEqual(json.loads(out)["rows"][0]["name"], label)
                elif fmt == "html":
                    self.assertIn(label, unescape(out))

    def test_step_labels_cannot_be_confused_at_a_slash(self):
        jobs = parse_jobs([
            {"name": "Build / UI", "steps": [{"name": "Test"}]},
            {"name": "Build", "steps": [{"name": "UI / Test"}]},
        ])
        with patch("stepdelta.public.compare_inputs", return_value=(jobs, jobs)):
            for fmt in ("text", "markdown"):
                text = unescape(run_cli("--public", *LINKS, "-f", fmt)[1])
                self.assertIn("Job 'Build / UI' / Step 'Test'", text)
                self.assertIn("Job 'Build' / Step 'UI / Test'", text)

    def test_closed_pipe_is_an_incomplete_report(self):
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as stream:
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "stepdelta", *EXAMPLES, "--check"],
                cwd=ROOT, stdout=stream, stderr=subprocess.PIPE, timeout=20,
            )
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertNotIn(b"Exception ignored", proc.stderr)
        self.assertNotIn(b"Traceback", proc.stderr)

    def test_standalone_app_runs_outside_checkout_and_never_overwrites(self):
        with TemporaryDirectory() as tmp:
            app = Path(tmp) / "stepdelta.pyz"
            build = [sys.executable, "-I", "-S", ROOT / "scripts/build_zipapp.py", app]
            subprocess.run(build, cwd=tmp, check=True, timeout=20)
            original = app.read_bytes()
            retry = subprocess.run(build, cwd=tmp, capture_output=True, timeout=20)
            self.assertEqual(retry.returncode, 2)
            self.assertEqual(original, app.read_bytes())
            proc = subprocess.run(
                [sys.executable, "-I", "-S", app, *EXAMPLES, "-f", "markdown"],
                cwd=tmp, capture_output=True, encoding="utf-8", timeout=20,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, (ROOT / "examples/report.md").read_text(encoding="utf-8"))
