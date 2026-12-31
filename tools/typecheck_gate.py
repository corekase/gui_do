#!/usr/bin/env python3
"""mypy regression gates (ratchets) for the shipped package and the demo.

Runs two scoped mypy checks and compares each error count against its committed
baseline:

  1. shipped package (gui_do) -- standard mypy over the package configured in
     pyproject.toml (files = ["gui_do"]); catches type-correctness regressions.
     Baseline: typecheck_baseline.txt.
  2. demo + entrypoint (features/, Bootstrap.py) -- mypy with
     --disallow-untyped-defs, enforcing the fully-typed (zero-untyped-def)
     demo code. gui_do is resolved from the source tree via MYPYPATH so the
     check runs whether or not the package is pip-installed.
     Baseline: typecheck_features_baseline.txt.

Each gate fails only when its count *rises* above its baseline, so legacy debt
is tracked but new regressions are blocked. As debt is burned down, lower the
baseline number to lock in the gain.

Baselines are environment-specific. They are valid for the pinned type-check
environment used by CI (see .github/workflows/typecheck.yml):

    mypy==2.5.0   pygame-ce==2.5.8   numpy==2.6.0

mypy resolves pygame/numpy from those installed stubs and gui_do imports both,
so a different stub version can shift the count. The runtime Python version
does *not* affect the total -- mypy reads stdlib types from typeshed, keyed on
the ``python_version`` config, not the running interpreter (verified: Python
3.13 and 3.14 both report the same baseline). If you bump any pin, recompute
the baselines and update these files.

Exit codes: 0 = all scopes at/below baseline, 1 = regression, 2 = setup error.

Usage:
    python tools/typecheck_gate.py    # needs mypy in this interpreter
"""

import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASELINE_FILE = HERE / "typecheck_baseline.txt"
FEATURES_BASELINE_FILE = HERE / "typecheck_features_baseline.txt"

# Each check: (label, extra mypy args, baseline file, env overrides or None).
CHECKS: tuple[tuple[str, tuple[str, ...], Path, dict[str, str] | None], ...] = (
    ("shipped package (gui_do)", (), BASELINE_FILE, None),
    (
        "demo + entrypoint (features/, Bootstrap.py)",
        ("--disallow-untyped-defs", "features/", "Bootstrap.py"),
        FEATURES_BASELINE_FILE,
        # Resolve gui_do from the source tree so this scope works whether or
        # not the package is pip-installed (CI runs the gate without it).
        {"MYPYPATH": str(ROOT)},
    ),
)


def _mypy_error_count(
    extra_args: tuple[str, ...], env_overrides: dict[str, str] | None
) -> int | None:
    """Run mypy and return its error count, or None if it could not summarize."""
    env = dict(os.environ)
    if env_overrides:
        env.update(env_overrides)
    result = subprocess.run(
        [sys.executable, "-m", "mypy", *extra_args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        env=env,
    )
    output = result.stdout + result.stderr
    if "No module named mypy" in output:
        print(
            "mypy is not installed for this interpreter.\n"
            f"Install it ({sys.executable} -m pip install mypy==2.5.0) or run "
            "the gate with a mypy-enabled python."
        )
        return None
    match = re.search(r"Found (\d+) error", output)
    if match:
        return int(match.group(1))
    if "Success: no issues found" in output:
        return 0
    print(output)
    print(f"mypy produced no recognizable summary (exit {result.returncode}).")
    return None


def _run_check(
    label: str,
    extra_args: tuple[str, ...],
    baseline_file: Path,
    env_overrides: dict[str, str] | None,
) -> int:
    """Run one scoped check; return an exit code (0 ok, 1 regression, 2 setup)."""
    if not baseline_file.exists():
        print(f"[{label}] Baseline file not found: {baseline_file}")
        return 2
    count = _mypy_error_count(extra_args, env_overrides)
    if count is None:
        return 2
    baseline = int(baseline_file.read_text().strip())
    if count > baseline:
        print(f"[{label}] REGRESSION: mypy reports {count} errors; baseline is {baseline}.")
        print("Fix the new errors, or update the baseline file if intentional.")
        return 1
    if count < baseline:
        print(
            f"[{label}] OK: {count} errors, baseline {baseline}. Debt reduced by "
            f"{baseline - count} -- lower the baseline in {baseline_file.name} "
            "to lock in the gain."
        )
        return 0
    print(f"[{label}] OK: {count} errors (at baseline {baseline}).")
    return 0


def main() -> int:
    worst = 0
    for label, extra_args, baseline_file, env_overrides in CHECKS:
        code = _run_check(label, extra_args, baseline_file, env_overrides)
        if code > worst:
            worst = code
    return worst


if __name__ == "__main__":
    sys.exit(main())
