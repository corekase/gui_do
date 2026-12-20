#!/usr/bin/env python3
"""mypy regression gate (ratchet).

Runs mypy over the shipped package (configuration lives in pyproject.toml) and
compares the error count against the committed baseline in
``typecheck_baseline.txt``. The gate fails only when the count *rises* above
the baseline, so legacy debt is tracked but new regressions are blocked. As
debt is burned down, lower the baseline number to lock in the gain.

The baseline is environment-specific. It is valid for the pinned type-check
environment used by CI (see .github/workflows/typecheck.yml):

    mypy==2.5.0   pygame-ce==2.5.8   numpy==2.5.5

mypy resolves pygame/numpy from those installed stubs and gui_do imports both,
so a different stub version can shift the count. The runtime Python version
does *not* affect the total -- mypy reads stdlib types from typeshed, keyed on
the ``python_version`` config, not the running interpreter (verified: Python
3.13 and 3.14 both report the same baseline). If you bump any pin, recompute
the baseline and update this file.

Usage:
    python tools/typecheck_gate.py    # needs mypy in this interpreter
"""

import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASELINE_FILE = HERE / "typecheck_baseline.txt"


def _mypy_error_count() -> int | None:
    """Run mypy and return its error count, or None if it could not summarize."""
    result = subprocess.run(
        [sys.executable, "-m", "mypy"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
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


def main() -> int:
    if not BASELINE_FILE.exists():
        print(f"Baseline file not found: {BASELINE_FILE}")
        return 2

    count = _mypy_error_count()
    if count is None:
        return 2

    baseline = int(BASELINE_FILE.read_text().strip())

    if count > baseline:
        print(f"REGRESSION: mypy reports {count} errors; baseline is {baseline}.")
        print("Fix the new errors, or update typecheck_baseline.txt if intentional.")
        return 1
    if count < baseline:
        print(
            f"OK: {count} errors, baseline {baseline}. Debt reduced by "
            f"{baseline - count} -- lower the baseline in typecheck_baseline.txt "
            "to lock in the gain."
        )
        return 0
    print(f"OK: {count} errors (at baseline).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
