"""Command-line entry point for Stepdelta."""
import argparse
import json
import math
import sys
from pathlib import Path

from . import __version__
from .compare import compare
from .html_report import render_html
from .parse import parse_jobs
from .report import render_table


def _load(path):
    try:
        if path == "-":
            data = json.load(sys.stdin)
        else:
            with Path(path).open(encoding="utf-8-sig") as handle:
                data = json.load(handle)
        return parse_jobs(data)
    except (OSError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError(f"{path!r} — {exc}") from exc


def _limit(value):
    number = float(value)
    if number < 0 or not math.isfinite(number):
        raise argparse.ArgumentTypeError("expected a non-negative finite number")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="stepdelta", description="Compare two GitHub Actions job exports offline.",
        epilog="Use - for one input from stdin. Exit codes: 0 report, 1 --check alert, 2 error.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("baseline", help="Older jobs JSON file")
    parser.add_argument("current", help="Newer jobs JSON file")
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
        parser.error("only one input can be stdin")
    try:
        report = compare(_load(args.baseline), _load(args.current),
                         seconds=args.seconds, percent=args.percent)
        if args.format == "json":
            out = json.dumps(report, indent=2, allow_nan=False)
        elif args.format == "html":
            out = render_html(report)
        else:
            out = render_table(report, markdown=args.format == "markdown")
        print(out)
    except BrokenPipeError:
        return 0
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    return int(args.check and any(row["flagged"] for row in report["rows"]))


if __name__ == "__main__":
    raise SystemExit(main())
