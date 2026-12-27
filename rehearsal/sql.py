"""Split a SQL script into statements, and into units that succeed or fail together."""

import re

_TOKEN = re.compile(
    r"""
      (?P<line>--[^\n]*)
    | (?P<block>/\*.*?\*/)
    | (?P<escaped>\b[eE]'(?:[^'\\]|\\.|'')*')
    | (?P<string>'(?:[^']|'')*')
    | (?P<name>"(?:[^"]|"")*")
    | (?P<end>;)
    """,
    re.VERBOSE | re.DOTALL,
)
_DOLLAR = re.compile(r"\$([A-Za-z_]\w*)?\$")


def split(script):
    statements, start, pos = [], 0, 0
    while pos < len(script):
        dollar = _DOLLAR.match(script, pos)
        if dollar and (pos == 0 or not (script[pos - 1].isalnum() or script[pos - 1] == "_")):
            close = script.find(dollar.group(0), dollar.end())
            pos = len(script) if close < 0 else close + len(dollar.group(0))
            continue
        token = _TOKEN.match(script, pos)
        if not token:
            pos += 1
        elif token.group("end"):
            statements.append(script[start:pos])
            pos = start = token.end()
        else:
            pos = token.end()
    statements.append(script[start:])
    return [s.strip() for s in statements if strip_comments(s)]


def strip_comments(sql):
    return re.sub(r"--[^\n]*|/\*.*?\*/", " ", sql, flags=re.DOTALL).strip()


def units(statements):
    """Group BEGIN ... COMMIT blocks. Everything else runs on its own."""
    out, block = [], None
    for s in statements:
        word = strip_comments(s).split(None, 1)[0].lower().rstrip(";")
        if block is None and word in ("begin", "start"):
            block = [s]
        elif block is not None:
            block.append(s)
            if word in ("commit", "end", "rollback"):
                out.append(block)
                block = None
        else:
            out.append([s])
    if block:
        out.append(block)
    return out
