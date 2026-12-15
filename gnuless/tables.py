"""Locate and load the measured tables."""
import json
from pathlib import Path

TABLE_DIR = Path(__file__).parent / "tables"
DEFAULT_TABLE = "26.04"


class TableError(Exception):
    pass


def available():
    """Return a list of (path, table) for every bundled table."""
    out = []
    for p in sorted(TABLE_DIR.glob("uutils-*.json")):
        out.append((p, json.loads(p.read_text("utf-8"))))
    return out


def load(selector=None):
    """selector: a file path, a uutils version ('0.12.0') or an Ubuntu release ('26.10')."""
    selector = selector or DEFAULT_TABLE
    path = Path(selector)
    if path.is_file():
        try:
            return json.loads(path.read_text("utf-8"))
        except (OSError, ValueError) as e:
            raise TableError(f"cannot read table {selector}: {e}")
    for _, t in available():
        if selector in (t["version"], t["ubuntu"]):
            return t
    names = ", ".join(f"{t['version']} (Ubuntu {t['ubuntu']})" for _, t in available())
    raise TableError(f"unknown table '{selector}'. Available: {names}")
