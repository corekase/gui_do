#!/usr/bin/env python3
"""Check documented python examples against a package's real public surface.

For every fenced ```python block in the given markdown files:
  * parse it (syntax), and
  * reject `from <pkg>.<submodule> import ...`, and
  * check every `from <pkg> import NAME` against the package's `__all__`.

Blocks are never executed here: side effects belong to the caller, which should run the
one example it newly wrote.

Importing the package needs its runtime dependencies (for gui_do: pygame-ce, numpy). On hosts
where pygame requires a driver, export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy first.
The manual and guide generator programs (`.github/skills/`) reference this script in their
completion gates; use it to gate any documentation change.

Usage:
    python scripts/verify_docs_examples.py README.md TUTORIAL.md MANUAL.md --package gui_do

Exit code is 1 when any problem is found, so it can gate a documentation change.
"""

from __future__ import annotations

import argparse
import ast
import importlib
import re
import sys
from pathlib import Path

BLOCK = re.compile(r"```python\n(.*?)```", re.S)


def exported_names(package: str) -> set[str]:
    module = importlib.import_module(package)
    names = getattr(module, "__all__", None)
    if names is None:
        return {n for n in dir(module) if not n.startswith("_")}
    return {str(name) for name in names}


def check_block(block: str, index: int, package: str, allowed: set[str]) -> list[str]:
    problems: list[str] = []
    try:
        tree = ast.parse(block)
    except SyntaxError as exc:
        return [f"block {index}: syntax error at line {exc.lineno}: {exc.msg}"]
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or not node.module:
            continue
        if node.module == package:
            problems.extend(
                f"block {index}: '{alias.name}' is not exported by {package}.__all__"
                for alias in node.names
                if alias.name != "*" and alias.name not in allowed
            )
        elif node.module.startswith(package + "."):
            problems.append(
                f"block {index}: submodule import '{node.module}' (use the {package} root)"
            )
    return problems


def check_file(path: Path, package: str, allowed: set[str]) -> list[str]:
    text = path.read_text(encoding="utf-8")
    problems: list[str] = []
    blocks = BLOCK.findall(text)
    for index, block in enumerate(blocks, 1):
        problems.extend(check_block(block, index, package, allowed))
    print(f"{path}: {len(blocks)} python block(s)")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("documents", nargs="+", type=Path)
    parser.add_argument("--package", required=True, help="importable package name, e.g. gui_do")
    args = parser.parse_args(argv)

    # Make the repo root importable so the package resolves even when this script is run
    # directly and no editable install is visible to the interpreter (sys.path[0] is the
    # script's own directory, not the cwd).
    repo_root = Path(__file__).resolve().parents[1]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    try:
        allowed = exported_names(args.package)
    except Exception as exc:  # surface the real import failure
        print(f"cannot import {args.package}: {exc}", file=sys.stderr)
        return 2
    print(f"{args.package}: {len(allowed)} exported name(s)")

    problems: list[str] = []
    for document in args.documents:
        if not document.exists():
            problems.append(f"{document}: missing")
            continue
        problems.extend(check_file(document, args.package, allowed))

    if problems:
        print("\nProblems:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("all documented examples resolve")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
