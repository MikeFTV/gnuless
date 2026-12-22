import json
import subprocess
import sys
from pathlib import Path

import pytest

from gnuless.cli import main
from gnuless.tables import TableError, available, load

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "examples" / "deploy.sh"

EXPECTED = {
    ("df", "-v"), ("sudo", "-E"), ("install", "--debug"), ("ln", "-d"),
    ("mv", "--no-copy"), ("split", "-u"), ("stat", "--cached"),
}


def test_deploy_example_exit_1_and_json(capsys):
    rc = main(["check", str(DEPLOY), "--json"])
    assert rc == 1
    doc = json.loads(capsys.readouterr().out)
    assert doc["files_checked"] == 1
    assert {(p["command"], p["option"]) for p in doc["problems"]} == EXPECTED
    p = doc["problems"][0]
    assert set(p) == {"file", "line", "column", "command", "option",
                      "reason", "source", "written"}
    assert p["line"] == 10 and p["column"] == 4
    assert doc["table"]["version"] == "0.10.0"


def test_clean_script_exit_0(tmp_path, capsys):
    f = tmp_path / "ok.sh"
    f.write_text("#!/bin/sh\nls -la\ncp -r a b\n")
    assert main(["check", str(f)]) == 0
    assert "no problems" in capsys.readouterr().out


def test_clean_json_has_empty_list(tmp_path, capsys):
    f = tmp_path / "ok.sh"
    f.write_text("ls\n")
    assert main(["check", str(f), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["problems"] == []


def test_directory_walk_finds_scripts_by_suffix_and_shebang(tmp_path, capsys):
    (tmp_path / "a.sh").write_text("ln -d a b\n")
    (tmp_path / "tool").write_text("#!/usr/bin/env bash\nln -d a b\n")
    (tmp_path / "notes.txt").write_text("ln -d a b\n")
    (tmp_path / "py").write_text("#!/usr/bin/python3\nln -d a b\n")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "hook.sh").write_text("ln -d a b\n")
    assert main(["check", str(tmp_path), "--json"]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert sorted(Path(p["file"]).name for p in doc["problems"]) == ["a.sh", "tool"]


def test_missing_path_exit_2(capsys):
    assert main(["check", "/nonexistent/zzz.sh"]) == 2
    assert "no such file" in capsys.readouterr().err


def test_unknown_table_exit_2(capsys):
    assert main(["check", str(DEPLOY), "--table", "9.9.9"]) == 2
    assert "unknown table" in capsys.readouterr().err


def test_table_by_version_release_and_path(capsys):
    for sel in ("0.12.0", "26.10", str(ROOT / "gnuless" / "tables" / "uutils-0.12.0.json")):
        main(["check", str(DEPLOY), "--json", "--table", sel])
        assert json.loads(capsys.readouterr().out)["table"]["version"] == "0.12.0"


def test_color_always_emits_ansi_never_does_not(capsys):
    main(["check", str(DEPLOY), "--color", "always"])
    assert "\x1b[" in capsys.readouterr().out
    main(["check", str(DEPLOY), "--color", "never"])
    assert "\x1b[" not in capsys.readouterr().out


def test_text_output_format(capsys):
    main(["check", str(DEPLOY), "--color", "never"])
    out = capsys.readouterr().out
    assert f"{DEPLOY}:10:4  df -v" in out
    assert "sudo-rs/issues/1299" in out
    assert out.strip().splitlines()[-1].startswith("7 problems in 1 file")


def test_module_entry_point_exit_code():
    r = subprocess.run([sys.executable, "-m", "gnuless", "check", str(DEPLOY)],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 1


def test_tables_command(capsys):
    assert main(["tables"]) == 0
    out = capsys.readouterr().out
    assert "uutils 0.10.0" in out and "uutils 0.12.0" in out


def test_bundled_tables_are_well_formed():
    tabs = available()
    assert len(tabs) >= 2
    for _, t in tabs:
        assert t["gnu_base"] and t["measured_on"] and t["source"]["url"].startswith("https://")
        assert len(t["commands"]) == 36
        for name, c in t["commands"].items():
            assert set(c["rejected"]) <= set(c["gnu_options"]), name


def test_load_error_type():
    with pytest.raises(TableError):
        load("nope")


def test_missing_path_beats_findings(capsys):
    deploy = Path(__file__).resolve().parent.parent / "examples" / "deploy.sh"
    assert main(["check", str(deploy), "/nope.sh"]) == 2
    assert "/nope.sh" in capsys.readouterr().err
