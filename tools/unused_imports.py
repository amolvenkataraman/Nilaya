"""List imports a module never uses (a small stand-in for a linter; no third-party code).

    python3 tools/unused_imports.py server/            # every .py under a folder
    python3 tools/unused_imports.py a.py b.py

Skips __init__.py (re-exports), star imports, `import x.y` used as x, and names listed in __all__.
"""

import ast
import sys
from pathlib import Path


def unused(path):
    tree = ast.parse(path.read_text(), str(path))
    imported = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                imported[(a.asname or a.name).split(".")[0]] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                if a.name != "*":
                    imported[a.asname or a.name] = node.lineno
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    for n in ast.walk(tree):  # names in string annotations and __all__
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            used.update(w for w in n.value.replace(".", " ").replace("[", " ").replace("]", " ").split() if w.isidentifier())
    return sorted((line, name) for name, line in imported.items() if name not in used)


def main(args):
    files = []
    for a in args:
        p = Path(a)
        files += sorted(p.rglob("*.py")) if p.is_dir() else [p]
    bad = 0
    for f in files:
        if f.name == "__init__.py" or "/migrations/" in f.as_posix():
            continue
        for line, name in unused(f):
            print(f"{f}:{line}: {name}")
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
