#!/usr/bin/env python3
"""Consistency audit for the gui_do intent documentation layer.

``docs/intent/`` is the normative source of truth for what the gui_do
systems are supposed to do (see ``docs/intent/index.md`` section 1). This
script verifies the layer is internally consistent so claims, tiers, and
index tables cannot drift apart:

1. File set     - ``docs/intent/`` contains exactly ``index.md``,
   ``root_api.md``, ``audit.md``, and one doc per gui_do subsystem listed
   in ``docs/architecture.md`` (subsystem tiers 1-10).
2. Schema       - every subsystem/root doc uses the canonical
   seven-section structure defined in ``index.md`` section 4.
3. Claims       - claim bullets match ``- **PREFIX-NNN**:``; ids are
   unique within a doc; each doc uses exactly one prefix; the prefix
   matches the doc's row in the ``index.md`` section 3 table.
4. Tiers        - each doc's ``| Tier |`` metadata matches the package's
   tier in ``docs/architecture.md``, parsed live (architecture.md is the
   source of truth; no tiers are hardcoded here). ``root_api.md`` is
   exempt (its tier is ``n/a``).
5. Index tables - the ``index.md`` section 3 prefix table has a row for
   every doc and no orphan rows; the section 5 tier table agrees with
   ``architecture.md`` and the section 3 prefixes.

Usage::

    python docs/intent/audit.py        # works from any cwd
    python docs/intent/audit.py -v     # also print per-doc claim counts

Exit code: 0 = all checks passed, 1 = problems found (printed).

Standard library only - no pygame, no virtualenv needed. Python >= 3.11.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent  # docs/intent
REPO = HERE.parent.parent  # repository root
ARCHITECTURE = REPO / "docs" / "architecture.md"
INDEX = HERE / "index.md"

# Files in docs/intent/ that are tooling, not intent docs.
NON_INTENT = {"audit.md"}

# Canonical section headings (index.md section 4). index.md and NON_INTENT
# files have their own structure and are exempt.
REQUIRED_SECTIONS = (
    "## 1. Purpose",
    "## 2. Scope & Boundaries",
    "## 3. Core Abstractions",
    "## 4. Operations",
    "## 5. Invariants",
    "## 6. Relationships",
    "## 7. Development Notes",
)

# gui_do subsystem tiers per docs/architecture.md. Tier 0 is the package
# root (no subsystems); tier 11 is the demo app (outside the package).
# If a new tier is ever added inside gui_do, extend this range.
SUBSYSTEM_TIERS = range(1, 11)

CLAIM_RE = re.compile(r"^- \*\*([A-Z0-9]+)-([0-9]{3,})\*\*:", re.MULTILINE)
TIER_RE = re.compile(r"^\|\s*Tier\s*\|\s*(\d+)", re.MULTILINE)
ARCH_TIER_RE = re.compile(r"^- Tier (\d+):", re.MULTILINE)
ARCH_PKG_RE = re.compile(r"`([a-z_]+)`")
# index.md section 3 prefix table: | `PREFIX` | name | `doc.md` |
IDX_PREFIX_RE = re.compile(
    r"^\| `([A-Z0-9]+)` \| [^|]+ \| `([^`]+\.md)` \|", re.MULTILINE
)
# index.md section 5 tier table: | N | System | `gui_do/pkg/` | `PREFIX` |
IDX_TIER_RE = re.compile(
    r"^\| (\d+) \| [^|]+ \| `gui_do/([^`/]+)/` \| `([A-Z0-9]+)` \|", re.MULTILINE
)


def parse_architecture_tiers(text: str) -> dict[str, int]:
    """Map package name -> tier from the docs/architecture.md tier list."""
    tiers: dict[str, int] = {}
    for line in text.splitlines():
        match = ARCH_TIER_RE.match(line)
        if match is None:
            continue
        tier = int(match.group(1))
        for pkg in ARCH_PKG_RE.findall(line):
            tiers[pkg] = tier
    return tiers


def parse_index_tables(text: str) -> tuple[dict[str, str], dict[str, tuple[int, str]]]:
    """Return (doc -> prefix, package -> (tier, prefix)) from index.md."""
    doc_prefix: dict[str, str] = {}
    for match in IDX_PREFIX_RE.finditer(text):
        doc_prefix[match.group(2)] = match.group(1)
    pkg_tier: dict[str, tuple[int, str]] = {}
    for match in IDX_TIER_RE.finditer(text):
        pkg_tier[match.group(2)] = (int(match.group(1)), match.group(3))
    return doc_prefix, pkg_tier


def audit() -> tuple[list[str], dict[str, int]]:
    """Run all checks. Return (problems, per-doc claim counts)."""
    problems: list[str] = []
    stats: dict[str, int] = {}

    if not ARCHITECTURE.is_file():
        return [f"missing {ARCHITECTURE}"], stats
    if not INDEX.is_file():
        return [f"missing {INDEX}"], stats

    arch_tiers = parse_architecture_tiers(ARCHITECTURE.read_text(encoding="utf-8"))
    idx_text = INDEX.read_text(encoding="utf-8")
    idx_prefix, idx_pkg_tier = parse_index_tables(idx_text)

    files = sorted(p.name for p in HERE.glob("*.md"))
    subsystems = {pkg for pkg, tier in arch_tiers.items() if tier in SUBSYSTEM_TIERS}
    expected = {"index.md", "root_api.md"} | NON_INTENT
    expected |= {f"{pkg}.md" for pkg in subsystems}

    # 1. File set.
    problems.extend(f"missing file: docs/intent/{name}" for name in sorted(expected - set(files)))
    problems.extend(
        f"unexpected file: docs/intent/{name} (register it or move it)"
        for name in sorted(set(files) - expected)
    )

    intent_docs = [f for f in files if f not in NON_INTENT]
    for name in intent_docs:
        txt = (HERE / name).read_text(encoding="utf-8")

        # 2. Section schema (index.md has its own structure).
        if name != "index.md":
            problems.extend(
                f"{name}: missing section '{section}'"
                for section in REQUIRED_SECTIONS
                if section not in txt
            )

        # 3. Claim grammar, uniqueness, single prefix, index agreement.
        claims = CLAIM_RE.findall(txt)
        ids = [f"{prefix}-{num}" for prefix, num in claims]
        stats[name] = len(ids)
        duplicates = [i for i, count in Counter(ids).items() if count > 1]
        if duplicates:
            problems.append(f"{name}: duplicate claim ids {sorted(duplicates)}")
        prefixes = {prefix for prefix, _ in claims}
        if len(prefixes) > 1:
            problems.append(f"{name}: mixed claim prefixes {sorted(prefixes)}")
        if prefixes:
            doc_prefix = idx_prefix.get(name)
            actual = next(iter(prefixes))
            if doc_prefix != actual:
                problems.append(
                    f"{name}: claim prefix {actual} != index section 3 table {doc_prefix}"
                )

        # 4. Tier metadata vs architecture.md.
        sub = name[:-3]
        if sub in subsystems:
            match = TIER_RE.search(txt)
            if match is None:
                problems.append(f"{name}: missing '| Tier |' metadata row")
            elif int(match.group(1)) != arch_tiers[sub]:
                problems.append(
                    f"{name}: tier {match.group(1)} != architecture.md tier {arch_tiers[sub]}"
                )
        if name != "root_api.md" and sub not in subsystems and name != "index.md":
            problems.append(f"{name}: '{sub}' is not a subsystem in architecture.md")

    # 5. Index tables.
    problems.extend(
        f"index.md section 3: no row for {name}"
        for name in intent_docs
        if name not in idx_prefix
    )
    problems.extend(
        f"index.md section 3: orphan row for nonexistent {doc}"
        for doc in sorted(idx_prefix)
        if doc not in files
    )
    problems.extend(
        f"index.md section 5: no row for subsystem '{pkg}'"
        for pkg in sorted(subsystems)
        if pkg not in idx_pkg_tier
    )
    for pkg, (tier, prefix) in sorted(idx_pkg_tier.items()):
        if pkg not in arch_tiers:
            problems.append(f"index.md section 5: unknown package '{pkg}'")
        elif arch_tiers[pkg] != tier:
            problems.append(
                f"index.md section 5: '{pkg}' tier {tier} != architecture.md tier {arch_tiers[pkg]}"
            )
        if idx_prefix.get(f"{pkg}.md") != prefix:
            problems.append(
                f"index.md section 5: '{pkg}' prefix {prefix} != section 3 table "
                f"{idx_prefix.get(f'{pkg}.md')}"
            )

    return problems, stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="print per-doc claim counts"
    )
    args = parser.parse_args(argv)

    problems, stats = audit()
    intent_docs = [name for name in stats if name not in NON_INTENT and name != "index.md"]
    total = sum(stats.values())
    print("gui_do intent-layer audit (docs/intent/)")
    print(f"  docs: {len(stats)} files, {total} claims across {len(intent_docs)} intent docs")
    if args.verbose:
        for name in sorted(stats):
            print(f"    {name:22} {stats[name]:4} claims")
    if problems:
        print(f"  PROBLEMS ({len(problems)}):")
        for problem in problems:
            print(f"    - {problem}")
        return 1
    print("  ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
