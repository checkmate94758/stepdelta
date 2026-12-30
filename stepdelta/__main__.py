"""Command-line entry point for Stepdelta."""
import argparse
import json
import math
import os
import sys
from contextlib import suppress
from pathlib import Path

from . import __version__
from .compare import compare
from .html_report import render_html
from .parse import parse_jobs
from .report import render_table


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Argument errors may quote URLs, tokens and private filesystem paths.
        super().error("invalid arguments, see --help for options and examples")

    def invalid(self, message):
        super().error(message)


def _load(path, label):
    if "://" in path:
        raise ValueError("for public GitHub run URLs use --public with two full run links")
    try:
        if path == "-":
            if hasattr(sys.stdin, "reconfigure"):
                sys.stdin.reconfigure(encoding="utf-8-sig")
            data = json.load(sys.stdin)
        else:
            with Path(path).open(encoding="utf-8-sig") as handle:
                data = json.load(handle)
        return parse_jobs(data)
    except (OSError, UnicodeError, json.JSONDecodeError, OverflowError, RecursionError):
        raise ValueError(f"{label} must be a readable UTF-8 JSON export") from None
    except ValueError as exc:
        raise ValueError(f"{label} — {exc}") from None


def _limit(value):
    number = float(value)
    if number < 0 or not math.isfinite(number):
        raise argparse.ArgumentTypeError("expected a non-negative finite number")
    return number


def main(argv=None):
    parser = _Parser(
        prog="stepdelta", description="Compare two GitHub Actions runs. Offline by default.",
        allow_abbrev=False, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples
  stepdelta before.json after.json
  stepdelta --public https://github.com/OWNER/REPO/actions/runs/123 https://github.com/OWNER/REPO/actions/runs/456

Use - for one local input from stdin. Only --public contacts api.github.com.
Exit codes are 0 for a report, 1 for a --check alert, and 2 for an error.""",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("baseline", help="Older jobs JSON file or public run URL")
    parser.add_argument("current", help="Newer jobs JSON file or public run URL")
    parser.add_argument("--public", action="store_true",
                        help="Read two public GitHub run URLs online without credentials")
    parser.add_argument("-f", "--format", choices=("text", "markdown", "json", "html"),
                        default="text", help="Report format (default: text)")
    parser.add_argument("--seconds", type=_limit, default=10,
                        help="Minimum slowdown in seconds (default: 10)")
    parser.add_argument("--percent", type=_limit, default=20,
                        help="Minimum slowdown in percent (default: 20)")
    parser.add_argument("--check", action="store_true",
                        help="Exit 1 if an unambiguous successful pair meets both slowdown limits")
    args = parser.parse_args(argv)
    if args.baseline == args.current == "-":
        parser.invalid("only one input can be stdin")
    try:
        if args.public:
            from .public import compare_inputs

            before, after = compare_inputs(args.baseline, args.current)
        else:
            before = _load(args.baseline, "baseline")
            after = _load(args.current, "current")
        report = compare(before, after, seconds=args.seconds, percent=args.percent)
        if args.format == "json":
            out = json.dumps(report, indent=2, allow_nan=False).replace("##[", "\\u0023\\u0023[")
        elif args.format == "html":
            out = render_html(report)
        else:
            out = render_table(report, markdown=args.format == "markdown")
    except ValueError as exc:
        parser.invalid(str(exc))
    except (OSError, RecursionError, OverflowError):
        parser.invalid("could not complete the comparison")
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(out, flush=True)
    except (OSError, ValueError):
        # Closed Windows pipes may raise EINVAL. Avoid a second flush on exit.
        with suppress(OSError, ValueError), open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        print("stepdelta: error: could not write the report", file=sys.stderr)
        return 2
    return int(args.check and any(row["flagged"] for row in report["rows"]))


if __name__ == "__main__":
    raise SystemExit(main())
