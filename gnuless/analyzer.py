"""Find options in shell scripts that a measured table says uutils rejects."""
import json
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .lexer import DYN, Lexer, commands

KEYWORDS = {"if", "then", "elif", "else", "do", "while", "until", "!", "{",
            "}", "fi", "done"}
SKIP_LINE = {"for", "case", "select", "function", "esac"}
BIN_DIRS = {"/bin", "/usr/bin", "/usr/local/bin", "/sbin", "/usr/sbin"}
ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\+?=")
NOTES = json.loads((Path(__file__).parent / "notes.json").read_text("utf-8"))

# sudo options that take a value (short, then long)
SUDO_SHORT_VALUE = set("CDgpRrTtUu")
SUDO_LONG_VALUE = {"user", "group", "chdir", "host", "prompt", "role", "type",
                   "other-user", "close-from", "command-timeout", "chroot"}


@dataclass
class Finding:
    file: str
    line: int
    column: int
    command: str
    option: str
    reason: str
    source: list = field(default_factory=list)
    written: str = ""

    def to_dict(self):
        return asdict(self)


def _command_name(word):
    t = word.text.lstrip("\\")
    if "/" in t:
        d, _, base = t.rpartition("/")
        if (d or "/") in BIN_DIRS:
            return base
    return t


class Analyzer:
    def __init__(self, table):
        self.table = table
        self.cmds = table["commands"]
        self.label = f"uutils {table['version']}"

    # -- public ------------------------------------------------------------
    def check_text(self, src, filename="<stdin>"):
        lx = Lexer(src)
        found = []
        for stream in lx.streams:
            for words in commands(stream):
                self._command(words, lx, filename, found)
        found.sort(key=lambda f: (f.line, f.column))
        return found

    # -- internals ---------------------------------------------------------
    def _add(self, found, lx, filename, word, idx, cmd, option, written, reason, source):
        line, col = lx.position(word.start + (idx if word.simple else 0))
        found.append(Finding(filename, line, col, cmd, option, reason, source, written))

    def _reject(self, found, lx, filename, word, idx, cmd, option, written):
        key = f"{cmd} {option}"
        note = NOTES.get(key)
        message = self.cmds[cmd]["rejected"][option]
        reason = f"{self.label} rejects it ({message})"
        source = [f"https://github.com/uutils/coreutils/releases/tag/{self.table['version']}"]
        if note:
            reason, source = note["reason"], note["sources"]
        self._add(found, lx, filename, word, idx, cmd, option, written, reason, source)

    def _command(self, words, lx, filename, found):
        words = list(words)
        for _ in range(20):  # wrappers can nest: sudo env timeout 5 ls
            while words and (words[0].text in KEYWORDS or ASSIGN.match(words[0].text)):
                words.pop(0)
            if not words or words[0].text in SKIP_LINE:
                return
            name = _command_name(words[0])
            args = words[1:]
            if name == "sudo":
                words = self._sudo(words[0], args, lx, filename, found)
            elif name == "env" or name == "timeout":
                words = self._table_wrapper(name, args, lx, filename, found)
            elif name in ("command", "exec", "nohup", "time"):
                words = self._plain_wrapper(name, args)
            elif name in self.cmds:
                self._options(name, args, lx, filename, found)
                return
            else:
                return

    def _plain_wrapper(self, name, args):
        i = 0
        while i < len(args) and args[i].text.startswith("-") and args[i].text != "--":
            if name == "command" and args[i].text in ("-v", "-V"):
                return []
            if name == "exec" and args[i].text == "-a":
                i += 1
            i += 1
        if i < len(args) and args[i].text == "--":
            i += 1
        return args[i:]

    def _table_wrapper(self, name, args, lx, filename, found):
        rest = self._options(name, args, lx, filename, found, stop_at_operand=True)
        if name == "timeout":
            return rest[1:]  # DURATION
        while rest and ASSIGN.match(rest[0].text):
            rest = rest[1:]
        return rest

    def _sudo(self, head, args, lx, filename, found):
        i = 0
        while i < len(args):
            w, t = args[i], args[i].text
            if t == "--":
                i += 1
                break
            if t.startswith("--") and len(t) > 2:
                name, eq, _ = t[2:].partition("=")
                if name == "preserve-env" and not eq:
                    self._reject_sudo(found, lx, filename, w, 0, "--preserve-env", t)
                elif name in SUDO_LONG_VALUE and not eq:
                    i += 1
            elif t.startswith("-") and len(t) > 1:
                for j, c in enumerate(t[1:], 1):
                    if c == DYN:
                        break
                    if c == "E":
                        self._reject_sudo(found, lx, filename, w, j if j > 1 else 0, "-E", "-E")
                    if c in SUDO_SHORT_VALUE:
                        if j == len(t) - 1:
                            i += 1
                        break
            else:
                break
            i += 1
        rest = args[i:]
        while rest and ASSIGN.match(rest[0].text):
            rest = rest[1:]
        return rest

    def _reject_sudo(self, found, lx, filename, word, idx, option, written):
        note = NOTES[f"sudo {option}"]
        self._add(found, lx, filename, word, idx, "sudo", option, written,
                  note["reason"], note["sources"])

    def _options(self, cmd, args, lx, filename, found, stop_at_operand=False):
        """Check the options of a table command. Return the words from the
        first operand on (only meaningful with stop_at_operand)."""
        info = self.cmds[cmd]
        opts, rejected = info["gnu_options"], info["rejected"]
        longs = [o for o in opts if o.startswith("--")]
        i = 0
        while i < len(args):
            w, t = args[i], args[i].text
            if t == "--":
                if stop_at_operand:
                    return args[i + 1:]
                break
            if t.startswith("--") and len(t) > 2 and t[2] != DYN:
                name, eq, _ = t.partition("=")
                full = name if name in opts else None
                if full is None:
                    cands = [o for o in longs if o.startswith(name)]
                    full = cands[0] if len(cands) == 1 else None
                if full:
                    if full in rejected:
                        self._reject(found, lx, filename, w, 0, cmd, full, name)
                    if opts[full] == "required" and not eq:
                        i += 1
            elif t.startswith("-") and len(t) > 1 and t[1] != "-":
                for j, c in enumerate(t[1:], 1):
                    key = "-" + c
                    if key not in opts:
                        break
                    if key in rejected:
                        self._reject(found, lx, filename, w, j if j > 1 else 0, cmd, key, key)
                    if opts[key] == "required":
                        if j == len(t) - 1:
                            i += 1
                        break
                    if opts[key] == "optional":
                        break
            elif stop_at_operand:
                return args[i:]
            i += 1
        return []
