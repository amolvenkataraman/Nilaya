"""Rename Python identifiers exactly: only NAME tokens change, never text inside strings or comments.

    python3 tools/rename_names.py server/ Old=New [Other=Next ...]
    python3 tools/rename_names.py server/ Old=New --strings 'users.ComptechUser=users.User'

--strings: exact replacements inside string literals too (each old text must be a whole dotted word there).
Migrations are skipped (they're regenerated). Prints the files it changed.
"""

import io
import re
import sys
import tokenize
from pathlib import Path


def rename(text, names, strings):
    spans = []
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.NAME and tok.string in names:
            spans.append((tok.start, tok.end, names[tok.string]))
        elif tok.type == tokenize.STRING and strings:
            new = tok.string
            for old, rep in strings.items():
                new = re.sub(rf"(?<![\w.]){re.escape(old)}(?![\w])", rep, new)
            if new != tok.string:
                spans.append((tok.start, tok.end, new))
    if not spans:
        return text
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    out = text
    for (sl, sc), (el, ec), new in sorted(spans, reverse=True):
        a, b = offsets[sl - 1] + sc, offsets[el - 1] + ec
        out = out[:a] + new + out[b:]
    return out


def main(argv):
    root, *rest = argv
    names, strings = {}, {}
    target = names
    for arg in rest:
        if arg == "--strings":
            target = strings
            continue
        old, new = arg.split("=", 1)
        target[old] = new
    root = Path(root)
    files = sorted(root.rglob("*.py")) if root.is_dir() else [root]
    for f in files:
        if "/migrations/" in f.as_posix():
            continue
        text = f.read_text()
        new = rename(text, names, strings)
        if new != text:
            f.write_text(new)
            print(f)


if __name__ == "__main__":
    main(sys.argv[1:])
