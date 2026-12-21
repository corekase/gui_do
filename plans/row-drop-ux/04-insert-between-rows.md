# Item 4 — Insert-between-rows gesture, padded seam, indicator

**Status: VERIFIED (2026-12-21)**

## Requirement

- Add an "insert between rows" drag to the existing gesture set.
- It uses the item-3 visual indicator.
- The between-rows area is **padded in the vertical** so the seam is easier to hit.

## Measured current state (code reading + probe)

- A gap-insert path already exists in `row_plan` (~1554): `gap_hit = max(gap, 28)`; when the aim
  falls in `[upper_band_bottom - gap_hit, lower_band_top + gap_hit]` it opens a row at the seam.
- **Defect (D-9):** the post-removal insertion only handles the upper-anchor case
  (`rows.insert(position + 1, ...)` guarded by `anchor in upper members`). When the upper band
  holds only the dragged window, the anchor falls back to the lower band, the guard fails, and the
  code falls through to a JOIN of the lower row — a gap aim there must open a row at the seam.
- No indicator (item 3 supplies it); padding is thin (72 px zone with gap=16).
- Pinned by `tests/test_row_layout_adapter.py::test_a_drop_between_two_rows_opens_a_row_in_the_gap`
  (upper-anchor case) — must stay green.

## Design (decisions D-8, D-9)

- New named handler attribute `row_gap_hit_pad: int = 40` replaces the hard-coded `gap_hit`.
  Hit zone = `[upper_bottom - row_gap_hit_pad, lower_top + row_gap_hit_pad]` (112 px with gap=16).
- Seam resolution becomes a pair of rows with explicit anchor side (D-9):
  - anchor from the upper band → insert AFTER the upper row's post-removal index;
  - anchor from the lower band → insert AT the lower row's post-removal index;
  - never fall through to a join when the aim is in the seam zone.
- The item-3 indicator for a gap aim draws exactly the hit zone (`kind="row"` strip spanning the
  work width, top = zone top, height = zone height) — what you see is what you hit. This couples
  item 4 to item 3's latch: the gap classification must set the indicator's row-strip rect to the
  seam zone (not the dragged window's slot).

## Changes

- `gui_do/layout/window_layout_handler.py`:
  - `row_gap_hit_pad` attribute (default 40) in `__init__`.
  - gap branch of `row_plan`: use `row_gap_hit_pad`; resolve anchor side; insert by side; remove
    the join fall-through for seam aims.
  - indicator (item 3): gap aim → `kind="row"` strip rect = seam zone.
- New tests `tests/test_window_insert_between_rows.py`:
  - seam aim (upper anchor) → new row between the two rows (existing pinned case, re-derived).
  - seam aim with the dragged window as the upper band's ONLY member → new row at the seam, NOT a
    join of the lower row (the D-9 defect).
  - padded zone: an aim `row_gap_hit_pad - 1` px inside the lower band → seam insert; an aim
    beyond the pad → join the lower band (pad boundary respected).
  - indicator parity mid-drag over the seam → `kind="row"`, rect = the seam zone.
  - `row_gap_hit_pad` is honoured when changed (tunable without touching classification code).

## Gate

New module + `test_row_layout_adapter.py` (gap case) → full suite → `ruff check .` → typecheck
gate → demo exit 124 → intent audit.

## Next action

Item 4 complete — all four planning steps executed and the gate is green. The row-drop UX plan
(items 1–4) is fully verified; no further items.

## Results

**Handler (`gui_do/layout/window_layout_handler.py`):** `row_gap_hit_pad = 40` (D-8) replaces the
hard-coded `max(gap, 28)` seam hit — the zone is `[upper_bottom - pad, lower_top + pad]` (112 px
with gap=16), tunable without touching classification. The gap branch tracks `anchor_side` and
always opens a row at the seam: an upper anchor inserts after the upper row, a lower anchor
inserts before the lower row, and the join fall-through is removed (D-9 — a dragged window alone
in the upper band no longer collapses into the lower row). `_drag_drop_gap_zone` latches the seam
`(top, height)` and is cleared per-tick, on commit, and on `reset_drag_preview`.

**Indicator (item 3 coupling):** `_latch_drag_drop_indicator` short-circuits on the latched zone —
a seam aim shows a work-width `kind="row"` strip at exactly the hit zone (D-8, "what you see is
what you hit"), clamped to the work area.

**Tests:** `tests/test_window_insert_between_rows.py` (6) — upper-anchor seam insert (pinned
adapter case re-derived through the drag path), D-9 lower-anchor seam insert (no join),
within-pad vs beyond-pad, indicator = seam zone, `row_gap_hit_pad` honoured. The adapter gap case
stays green (`tests/test_row_layout_adapter.py`, 13 OK).

| Gate | Result |
| --- | --- |
| Item module | 6 tests OK |
| `test_row_layout_adapter.py` | 13 tests OK |
| Full suite | **4993 OK** (4987 + 6) |
| `ruff check .` | clean |
| Typecheck (pinned mypy 2.5.0) | OK: 450 at baseline |
| Demo headless | exit 124 |
| Intent audit | 22 files, 642 claims — PASSED |

**Intent:** no re-point needed. LAY-033 (pointer owns the gap seam), LAY-049 (committed-session
resolution), LAY-056 (gap drop opens a row) and LAY-060 (floor fallback) are consistent with the
item-4 behaviour; D-9 closes a LAY-056 violation (the old join fall-through).