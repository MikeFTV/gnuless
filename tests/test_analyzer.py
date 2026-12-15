import pytest

from gnuless.analyzer import Analyzer
from gnuless.tables import load


@pytest.fixture(scope="module")
def an():
    return Analyzer(load("0.12.0"))


def opts(an, src):
    return [(f.command, f.option, f.line, f.column) for f in an.check_text(src, "t.sh")]


def test_simple_rejected_short(an):
    assert opts(an, "ln -d a b\n") == [("ln", "-d", 1, 4)]


def test_accepted_options_are_silent(an):
    assert opts(an, "ls -la --color=auto /tmp\nrm -rf x\n") == []


def test_cluster_reports_each_rejected_char_with_column(an):
    assert opts(an, "ln -sFd a b\n") == [("ln", "-F", 1, 6), ("ln", "-d", 1, 7)]


def test_short_option_with_attached_value_ends_cluster(an):
    # -n takes a value, so "5df" is data, not options.
    assert opts(an, "head -n5df file\n") == []


def test_short_option_value_in_next_word_is_skipped(an):
    assert opts(an, "split -l -u file\n") == []


def test_long_option_with_equals(an):
    assert opts(an, "stat --cached=never x\n") == [("stat", "--cached", 1, 6)]


def test_long_option_value_in_next_word_is_not_an_option(an):
    assert opts(an, "sort --key --debug\n") == []


def test_unique_abbreviation_resolved(an):
    got = an.check_text("mv --no-co a b\n", "t.sh")
    assert [(f.option, f.written) for f in got] == [("--no-copy", "--no-co")]


def test_ambiguous_abbreviation_ignored(an):
    assert opts(an, "mv --no a b\n") == []


def test_double_dash_stops_option_parsing(an):
    assert opts(an, "ln -- -d a\n") == []


def test_options_after_operands_still_checked(an):
    assert opts(an, "ln a b -d\n") == [("ln", "-d", 1, 8)]


def test_comment_ignored(an):
    assert opts(an, "# ln -d a b\necho hi # ln -d\n") == []


def test_line_continuation(an):
    src = "ln -s \\\n   -d a b\n"
    assert opts(an, src) == [("ln", "-d", 2, 4)]


def test_separators(an):
    src = "true && ln -d a b; false || mv --no-copy a b | cat\n"
    assert [o[:2] for o in opts(an, src)] == [("ln", "-d"), ("mv", "--no-copy")]


def test_command_substitution_and_backticks(an):
    src = 'x=$(stat --cached=never f)\ny=`ln -d a b`\necho "$(split -u f)"\n'
    assert [(o[1], o[2]) for o in opts(an, src)] == [("--cached", 1), ("-d", 2), ("-u", 3)]


def test_command_after_substitution_keeps_its_arguments(an):
    assert opts(an, "ln $(echo x) -d b\n") == [("ln", "-d", 1, 14)]


def test_prefixes(an):
    src = ("FOO=1 ln -d a b\n"
           "env A=1 ln -d a b\n"
           "command ln -d a b\n"
           "exec ln -d a b\n"
           "nohup ln -d a b\n"
           "time ln -d a b\n"
           "timeout 5 ln -d a b\n"
           "env -i FOO=1 timeout -k 1 5 ln -d a b\n")
    assert [o[2] for o in opts(an, src)] == list(range(1, 9))


def test_command_v_is_not_a_run(an):
    assert opts(an, "command -v ln -d\n") == []


def test_absolute_path(an):
    assert opts(an, "/usr/bin/ln -d a b\n/bin/mv --no-copy a b\n") == [
        ("ln", "-d", 1, 13), ("mv", "--no-copy", 2, 9)]


def test_unknown_path_not_matched(an):
    assert opts(an, "./ln -d a b\n/opt/x/ln -d a b\n") == []


def test_sudo_dash_e(an):
    got = opts(an, "sudo -E make install\n")
    assert got == [("sudo", "-E", 1, 6)]


def test_sudo_cluster_and_value_options(an):
    assert opts(an, "sudo -u root -E ls\n") == [("sudo", "-E", 1, 14)]
    assert opts(an, "sudo -Eu root ls\n") == [("sudo", "-E", 1, 6)]
    assert opts(an, "sudo -u E ls\n") == []


def test_sudo_preserve_env_long(an):
    assert opts(an, "sudo --preserve-env cmd\n")[0][:2] == ("sudo", "--preserve-env")
    assert opts(an, "sudo --preserve-env=PATH cmd\n") == []


def test_sudo_runs_a_rejected_command(an):
    assert opts(an, "sudo -n ln -d a b\n") == [("ln", "-d", 1, 12)]


def test_heredoc_body_skipped(an):
    src = "cat <<EOF\nln -d a b\nEOF\nln -d a b\n"
    assert [o[2] for o in opts(an, src)] == [4]


def test_quoted_text_is_data(an):
    assert opts(an, "echo 'ln -d a b'\necho \"ln -d\"\n") == []


def test_quoted_option_still_an_option(an):
    assert opts(an, 'ln "-d" a b\n') == [("ln", "-d", 1, 4)]


def test_redirections_are_not_arguments(an):
    assert opts(an, "ln -s a b 2>/dev/null >out <in -d\n") == [("ln", "-d", 1, 32)]


def test_variable_command_not_resolved(an):
    assert opts(an, "$LN -d a b\n") == []


def test_negative_numbers_and_dash_are_operands(an):
    assert opts(an, "seq -1 3\ntr -d - x\nhead -5 f\n") == []


def test_if_while_keywords(an):
    src = "if ln -d a b; then\n  echo ok\nfi\nwhile ! ln -d a b; do :; done\n"
    assert [o[2] for o in opts(an, src)] == [1, 4]


def test_options_unknown_to_gnu_ignored(an):
    assert opts(an, "chmod -x file\nls --no-such-option\n") == []


def test_table_choice_changes_nothing_for_shared_rejects():
    a10 = Analyzer(load("26.04"))
    assert [f.option for f in a10.check_text("df -v\n", "t")] == ["-v"]
    assert a10.label == "uutils 0.10.0"
