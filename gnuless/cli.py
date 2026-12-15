"""Command line interface."""
import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .analyzer import Analyzer
from .tables import DEFAULT_TABLE, TableError, available, load

SHELLS = ("sh", "bash", "dash", "ksh", "zsh", "ash")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__"}


def _is_script(path):
    if path.suffix in (".sh", ".bash"):
        return True
    try:
        with open(path, "rb") as f:
            first = f.readline(200)
    except OSError:
        return False
    if not first.startswith(b"#!"):
        return False
    interp = first[2:].split()
    names = {w.rsplit(b"/", 1)[-1] for w in interp[:2]}
    return any(s.encode() in names for s in SHELLS)


def collect(paths):
    files, missing = [], []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            for root, dirs, names in os.walk(path):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                for n in sorted(names):
                    fp = Path(root) / n
                    if fp.is_file() and _is_script(fp):
                        files.append(fp)
        elif path.is_file():
            files.append(path)
        else:
            missing.append(p)
    return files, missing


class Painter:
    def __init__(self, on):
        self.on = on

    def __call__(self, code, text):
        return f"\x1b[{code}m{text}\x1b[0m" if self.on else text


def render(findings, nfiles, table, paint):
    lines = []
    for f in findings:
        pos = paint("1", f"{f.file}:{f.line}:{f.column}")
        lines.append(f"{pos}  {paint('1;31', f.command + ' ' + f.option)}")
        if f.written and f.written != f.option:
            lines.append(f"    written as {paint('33', f.written)}")
        lines.append(f"    {f.reason}")
        for src in f.source:
            lines.append(f"    {paint('2', 'source: ' + src)}")
    t = table
    meta = f"table uutils {t['version']} (Ubuntu {t['ubuntu']}), measured {t['measured_on']}"
    if findings:
        word = "problem" if len(findings) == 1 else "problems"
        fw = "file" if nfiles == 1 else "files"
        lines.append(paint("1;31", f"{len(findings)} {word}") + f" in {nfiles} {fw}; {meta}")
    else:
        fw = "file" if nfiles == 1 else "files"
        lines.append(paint("1;32", "no problems") + f" in {nfiles} {fw}; {meta}")
    return "\n".join(lines)


def build_parser():
    ap = argparse.ArgumentParser(
        prog="gnuless",
        description="Report shell script options that uutils coreutils (Ubuntu "
                    "26.04/26.10 default) and sudo-rs reject but GNU accepts.")
    ap.add_argument("--version", action="version", version=f"gnuless {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ck = sub.add_parser("check", help="check scripts and directories")
    ck.add_argument("paths", nargs="+", metavar="PATH")
    ck.add_argument("--json", action="store_true", help="machine-readable output")
    ck.add_argument("--table", metavar="NAME",
                    help=f"table to use: uutils version, Ubuntu release or a JSON file "
                         f"(default: Ubuntu {DEFAULT_TABLE})")
    ck.add_argument("--color", choices=("auto", "always", "never"), default="auto")
    sub.add_parser("tables", help="list the bundled measured tables")
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.cmd == "tables":
        for p, t in available():
            n = sum(len(c["rejected"]) for c in t["commands"].values())
            print(f"uutils {t['version']}  Ubuntu {t['ubuntu']}  measured {t['measured_on']}  "
                  f"GNU base {t['gnu_base']}  {n} rejected options")
        return 0
    try:
        table = load(args.table)
    except TableError as e:
        print(f"gnuless: {e}", file=sys.stderr)
        return 2
    files, missing = collect(args.paths)
    for m in missing:
        print(f"gnuless: no such file or directory: {m}", file=sys.stderr)
    an = Analyzer(table)
    findings = []
    for fp in files:
        try:
            text = fp.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            print(f"gnuless: cannot read {fp}: {e}", file=sys.stderr)
            missing.append(str(fp))
            continue
        findings += an.check_text(text, str(fp))
    if args.json:
        doc = {"table": {"tool": table["tool"], "version": table["version"],
                         "ubuntu": table["ubuntu"], "measured_on": table["measured_on"],
                         "gnu_base": table["gnu_base"]},
               "files_checked": len(files),
               "problems": [f.to_dict() for f in findings]}
        print(json.dumps(doc, indent=2, ensure_ascii=False))
    else:
        on = args.color == "always" or (
            args.color == "auto" and sys.stdout.isatty() and "NO_COLOR" not in os.environ)
        print(render(findings, len(files), table, Painter(on)))
    if findings:
        return 1
    return 2 if missing else 0
