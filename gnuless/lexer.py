"""A small shell tokenizer that keeps source offsets.

It is not a full shell parser. It knows enough about quoting, continuations,
comments, here-documents, redirections and command substitution to split a
script into simple commands and to say where each word starts.
"""
import re
from collections import namedtuple

Word = namedtuple("Word", "text start simple")
Op = namedtuple("Op", "text")

DYN = "\x00"  # stands for any expansion ($x, ${x}, $(...), backticks)
_REDIR = re.compile(r"(<<<|<<-|<<|>>|[<>]&?|>\||&>>?)")
_WORD_END = set(" \t\n;&|()<>")


class Lexer:
    def __init__(self, src):
        self.src = src
        self.streams = []
        self._heredocs = []
        self.lex(0, None)

    # -- helpers -----------------------------------------------------------
    def _skip_braces(self, i):
        """src[i] == '{' after '$': return index after the matching '}'."""
        depth, n = 0, len(self.src)
        while i < n:
            c = self.src[i]
            if c == "\\":
                i += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
        return n

    def _skip_arith(self, i):
        """src[i:i+2] == '((' : return index after the matching '))'."""
        depth, n = 0, len(self.src)
        while i < n:
            c = self.src[i]
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
        return n

    def _dollar(self, i):
        """Handle '$' at src[i]; return (new_index, text_to_append)."""
        s, n = self.src, len(self.src)
        nxt = s[i + 1] if i + 1 < n else ""
        if nxt == "(":
            if s.startswith("((", i + 1):
                return self._skip_arith(i + 1), DYN
            return self.lex(i + 2, ")"), DYN
        if nxt == "{":
            return self._skip_braces(i + 1), DYN
        if nxt == "'":
            j = s.find("'", i + 2)
            j = n if j < 0 else j
            return j + 1, s[i + 2:j]
        m = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9@*#?!$-]").match(s, i + 1)
        if m:
            return m.end(), DYN
        return i + 1, "$"

    def _read_word(self, i, end, out):
        s, n = self.src, len(self.src)
        start, parts, simple = i, [], True
        while i < n:
            c = s[i]
            if c in _WORD_END or c == end:
                break
            if c == "\\":
                simple = False
                if i + 1 < n and s[i + 1] == "\n":
                    i += 2
                else:
                    parts.append(s[i + 1:i + 2])
                    i += 2
            elif c == "'":
                simple = False
                j = s.find("'", i + 1)
                j = n if j < 0 else j
                parts.append(s[i + 1:j])
                i = j + 1
            elif c == '"':
                simple = False
                i += 1
                while i < n and s[i] != '"':
                    if s[i] == "\\":
                        parts.append(s[i + 1:i + 2])
                        i += 2
                    elif s[i] == "$":
                        i, t = self._dollar(i)
                        parts.append(t)
                    elif s[i] == "`":
                        i = self.lex(i + 1, "`")
                        parts.append(DYN)
                    else:
                        parts.append(s[i])
                        i += 1
                i += 1
            elif c == "$":
                simple = False
                i, t = self._dollar(i)
                parts.append(t)
            elif c == "`":
                simple = False
                i = self.lex(i + 1, "`")
                parts.append(DYN)
            else:
                parts.append(c)
                i += 1
        text = "".join(parts)
        if i == start:  # safety: always make progress
            i += 1
        return Word(text, start, simple and s[start:i] == text), i

    # -- main loop ---------------------------------------------------------
    def lex(self, i, end):
        s, n = self.src, len(self.src)
        out = []
        self.streams.append(out)
        depth = 0
        while i < n:
            c = s[i]
            if c in " \t":
                i += 1
            elif c == "\\" and s.startswith("\n", i + 1):
                i += 2
            elif c == "\n":
                out.append(Op(";"))
                i += 1
                for delim, strip in self._heredocs:
                    i = self._skip_heredoc(i, delim, strip)
                self._heredocs = []
            elif c == "#":
                j = s.find("\n", i)
                i = n if j < 0 else j
            elif c == end and end == "`":
                return i + 1
            elif c == ")":
                if end == ")" and depth == 0:
                    return i + 1
                depth = max(0, depth - 1)
                out.append(Op(")"))
                i += 1
            elif c == "(":
                depth += 1
                out.append(Op("("))
                i += 1
            elif c == ";":
                i += 2 if s[i + 1:i + 2] in (";", "&") else 1
                out.append(Op(";"))
            elif c == "&" and s[i + 1:i + 2] != ">":
                i += 2 if s.startswith("&&", i) else 1
                out.append(Op("&"))
            elif c == "|":
                i += 2 if s[i + 1:i + 2] in ("|", "&") else 1
                out.append(Op("|"))
            elif c in "<>&":
                if c in "<>" and s[i + 1:i + 2] == "(":
                    i = self.lex(i + 2, ")")
                    continue
                m = _REDIR.match(s, i)
                op = m.group(1)
                i = m.end()
                while i < n and s[i] in " \t":
                    i += 1
                if i < n and s[i] not in "\n;|&()":
                    target, i = self._read_word(i, end, [])
                    if op in ("<<", "<<-"):
                        self._heredocs.append((target.text, op == "<<-"))
            else:
                word, j = self._read_word(i, end, out)
                if word.text.isdigit() and j < n and s[j] in "<>" and s[j + 1:j + 2] != "(":
                    i = j  # file descriptor prefix of a redirection
                else:
                    out.append(word)
                    i = j
        return n

    def _skip_heredoc(self, i, delim, strip):
        s, n = self.src, len(self.src)
        while i < n:
            j = s.find("\n", i)
            line = s[i:] if j < 0 else s[i:j]
            i = n if j < 0 else j + 1
            if (line.lstrip("\t") if strip else line) == delim:
                break
        return i

    def position(self, offset):
        """1-based (line, column) of a source offset."""
        line = self.src.count("\n", 0, offset) + 1
        col = offset - (self.src.rfind("\n", 0, offset) + 1) + 1
        return line, col


def commands(stream):
    """Split one token stream into simple commands (lists of Word)."""
    cmd = []
    for tok in stream:
        if isinstance(tok, Op):
            if cmd:
                yield cmd
            cmd = []
        else:
            cmd.append(tok)
    if cmd:
        yield cmd
