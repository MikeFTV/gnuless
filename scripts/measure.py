#!/usr/bin/env python3
"""Measure which GNU coreutils options a uutils binary rejects.

Usage: measure.py --binary PATH --version 0.12.0 --ubuntu 26.10 \
           --source-url URL --out gnuless/tables/uutils-0.12.0.json

The GNU option list comes from `<cmd> --help` of the coreutils installed on
this machine. Each option is then probed on the multicall uutils binary as
`coreutils <cmd> <option> [value] --help`, in an empty temporary directory.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

COMMANDS = ("ls cp mv rm mkdir date sort head tail cut tr wc stat touch chmod "
            "chown ln readlink realpath du df env timeout mktemp basename "
            "dirname tee uniq cat printf seq install split nl od fold").split()

REJECT_RE = re.compile(
    r"unrecognized|unexpected argument|invalid option|not implemented",
    re.IGNORECASE)
LONG_RE = re.compile(r"^--([\w-]+)(\[=[^\]]*\]|=\S+| [A-Z]\S*)?$")
SHORT_RE = re.compile(r"^-([A-Za-z0-9])(\[[^\]]*\]| ?[A-Z\[]\S*)?$")
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "LANG": "C"}


def run(argv, cwd, timeout=5):
    try:
        p = subprocess.run(argv, cwd=cwd, env=ENV, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr)
    except subprocess.TimeoutExpired:
        return None, "timeout"


def classify_arg(arg):
    """'none', 'required' or 'optional' from the argument part of a help item."""
    if not arg:
        return "none"
    arg = arg.strip()
    if arg.startswith("[") :
        return "optional"
    return "required"


def parse_help(text):
    """Return {option: 'none'|'required'|'optional'} from GNU --help text."""
    opts = {}
    in_section = False  # cut: "-M" below is a range form, not an option
    for line in text.splitlines():
        if line and not line[0].isspace():
            in_section = line.startswith("Each range is one of")
            continue
        if in_section:
            continue
        m = re.match(r"^( {1,8})(-.*)$", line)
        if not m:
            continue
        head = re.split(r"\s{2,}", m.group(2).strip(), maxsplit=1)[0]
        parts = [p.strip() for p in head.split(",") if p.strip()]
        found = {}
        for p in parts:
            lm, sm = LONG_RE.match(p), SHORT_RE.match(p)
            if lm:
                arg = lm.group(2) or ""
                kind = "optional" if arg.startswith("[") else (
                    "required" if arg else "none")
                found["--" + lm.group(1)] = kind
            elif sm:
                arg = sm.group(2) or ""
                found["-" + sm.group(1)] = classify_arg(arg)
        # `-n, --lines=NUM` : the short form shares the long form's argument.
        kinds = {k for k in found.values() if k != "none"}
        if kinds:
            for k, v in found.items():
                if v == "none" and k.startswith("--") is False and len(found) > 1:
                    found[k] = sorted(kinds)[0] if len(kinds) == 1 else v
        opts.update(found)
    for skip in ("--help", "--version"):
        opts.pop(skip, None)
    return opts


# Dummy values tried in turn when a value-taking option answers "invalid value".
DUMMIES = ("1", "never", "auto", "full-iso", "name", "size", "b", "a")


def probe_argv(binary, cmd, opt, kind, value="1"):
    if kind == "required":
        if opt.startswith("--"):
            return [binary, cmd, f"{opt}={value}", "--help"]
        return [binary, cmd, opt, value, "--help"]
    return [binary, cmd, opt, "--help"]


def probe(binary, cmd, opt, kind, cwd):
    """Return (rejected_message_or_None, conclusive)."""
    code, msg = None, ""
    for value in (DUMMIES if kind == "required" else ("",)):
        code, msg = run(probe_argv(binary, cmd, opt, kind, value), cwd)
        if code not in (0, None) and REJECT_RE.search(msg):
            first = next(l for l in msg.splitlines() if REJECT_RE.search(l))
            return first.strip()[:200], True
        if code == 0:
            return None, True
        if "invalid" not in msg.lower():
            break
    return None, False


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--binary", required=True, help="uutils multicall binary")
    ap.add_argument("--version", required=True)
    ap.add_argument("--ubuntu", required=True, help="Ubuntu release, e.g. 26.04")
    ap.add_argument("--source-url", required=True)
    ap.add_argument("--archive", help="downloaded archive, for its sha256")
    ap.add_argument("--note", default="")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    rc, out = run([a.binary, "--version"], tempfile.gettempdir())
    uu_version = out.strip().splitlines()[0] if out.strip() else "unknown"
    gnu_rc, gnu_ver = run(["ls", "--version"], tempfile.gettempdir())
    gnu_version = re.search(r"(\d+\.\d+(?:\.\d+)?)\s*$", gnu_ver.splitlines()[0]).group(1)

    table = {
        "tool": "uutils coreutils",
        "version": a.version,
        "binary_reports": uu_version,
        "ubuntu": a.ubuntu,
        "measured_on": datetime.date.today().isoformat(),
        "gnu_base": gnu_version,
        "source": {
            "url": a.source_url,
            "archive_sha256": sha256(a.archive) if a.archive else None,
            "sha256_published_upstream": False,
            "note": a.note,
        },
        "probe": "coreutils <cmd> <option> [1] --help; rejected when the output "
                 "matches unrecognized|unexpected argument|invalid option|not implemented "
                 "and the exit code is not 0",
        "commands": {},
    }
    for cmd in COMMANDS:
        rc, help_text = run([cmd, "--help"], tempfile.gettempdir())
        opts = parse_help(help_text)
        rejected, inconclusive = {}, []
        with tempfile.TemporaryDirectory(prefix="gnuless-probe-") as tmp:
            for opt, kind in sorted(opts.items()):
                message, conclusive = probe(a.binary, cmd, opt, kind, tmp)
                if message:
                    rejected[opt] = message
                elif not conclusive:
                    inconclusive.append(opt)
        table["commands"][cmd] = {
            "gnu_options": opts,
            "rejected": rejected,
            "inconclusive": inconclusive,
        }
        print(f"{cmd}: {len(opts)} GNU options, {len(rejected)} rejected, "
              f"{len(inconclusive)} inconclusive", file=sys.stderr)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(table, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    main()
