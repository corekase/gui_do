# Item 1 — Row management invariants

**Status: VERIFIED** (2026-12-21; gate results below)

## Requirement

- Minimum number of rows is **1**, and that row may be empty.
- Maximum number of rows is the **number of windows** in the display work area.
- A window closed while it was the **sole member of its row** → that row is removed.

## Measured current state (probe, 2026-12-21)

- One row initially; bottom-edge drop of a sole member creates a second row; hiding that member
  removes its row ✓ (already correct).
- Hiding ALL windows → `arrange_windows` early-returns on `not windows` → `_row_rows` stays stale
  (holds every hidden window) ✗.
- Fresh scene / empty window set → `row_state_for([])` → `[]` ✗ (want `[[]]`, decision D-1/D-2).

## Design (decisions D-1, D-2)

Handler-owned invariant; pure engine (`row_layout.py`) untouched. Three write points normalize:

1. `arrange_windows` (~945): when enabled/forced and the window set is empty, set
   `_row_rows = [[]]` and return (instead of returning with stale structure).
2. `row_state_for` (~1036): seed `[[]]` (not `[]`) when the window set is empty and no rows
   survive.
3. `row_layout` (~1366): write-back guard — `self._row_rows = surviving if surviving or windows
   else [[]]` (the engine's `_clean` drops the empty row, the handler keeps the min-1 state).

Max-rows ≤ window-count holds by construction (every non-empty row holds ≥ 1 member; empty rows
exist only at zero windows, exactly one). No enforcement code needed — pinned by tests instead.

## Changes

- `gui_do/layout/window_layout_handler.py`: the three normalization points above.
- New tests `tests/test_row_management_invariants.py`:
  - fresh scene + `arrange_windows(force=True)` → `_row_rows == [[]]`.
  - hide every window → `_row_rows == [[]]`, no stale members, no windows placed.
  - hide the sole member of one of several rows → that row removed, others untouched.
  - remove the last row's sole member → `[[]]` remains.
  - show a window into `[[]]` → it lands in a fresh `[[w]]` row (no empty-row residue).
  - gesture sequence (open/drop/close) → rows ≤ visible window count at every step.
- Existing modules expected green unchanged: `test_row_layout.py` (engine contract),
  `test_row_layout_adapter.py` (no test pins `row_state_for([])`; verified by reading the file).

## Gate

`tests/test_row_management_invariants.py` + `test_row_layout*.py` + `test_window_layout_*.py` →
full suite → `ruff check .` → `python tools/typecheck_gate.py` → demo exit 124.

## Next action

1. Apply the three handler normalizations.
2. Write `tests/test_row_management_invariants.py`.
3. Run the gate; record results below, flip status, update README board.

## Results

- Implemented: three handler normalization points in `window_layout_handler.py`
  (`arrange_windows` empty-set → `[[]]`; `row_state_for` empty seed → `[[]]`; `row_layout`
  write-back keeps `[[]]` when the window set is empty). Pure engine untouched.
- `tests/test_row_management_invariants.py`: 7 tests, all pass (min-1 empty row on fresh scene /
  empty set / after hiding all; show-into-empty creates a real row; sole-member close removes only
  its row; last-row close leaves `[[]]`; row count ≤ window count across a drop sequence).
- Gate (all green):
  - item module + row-layout family (59 tests) OK;
  - full suite `Ran 4969 tests ... OK` (~11 s);
  - `ruff check .` → All checks passed (fixed one trailing-newline W292 in the new test);
  - typecheck gate → **450 errors, at baseline** (pinned env mypy==2.5.0 venv at
    `~/.hermes/cache/scratch/mypy-pin-venv`; the host's mypy 2.4.0 reports 451 on HEAD too —
    environment skew, not a regression; verified by diffing mypy output before/after: only
    line-number shifts);
  - demo headless → exit 124.
- No intent-doc change needed for this item (behaviour is additive state policy; LAY-030's
  row-model claim is unaffected). Audit re-runs at item 2/4 closeout when LAY-033 is re-pointed.