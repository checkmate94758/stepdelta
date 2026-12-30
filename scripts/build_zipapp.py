"""Build a standalone Stepdelta .pyz using only the Python standard library."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("__init__", "__main__", "compare", "html_report", "parse", "public", "report")


def build(output: Path) -> None:
    package = ROOT / "stepdelta"
    if package.is_symlink() or {p.stem for p in package.glob("*.py")} != set(MODULES):
        raise ValueError("unexpected source files")
    files = {"__main__.py": b"from stepdelta.__main__ import main\nraise SystemExit(main())\n"}
    for name in ["LICENSE", *(f"stepdelta/{item}.py" for item in MODULES)]:
        path = ROOT / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("missing source or license")
        files[name] = path.read_bytes().replace(b"\r\n", b"\n")
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "x") as bundle:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="build_zipapp.py", description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        build(args.output)
    except FileExistsError:
        parser.error("choose a new output file")
    except (OSError, ValueError):
        parser.error("check the source tree and output directory")
