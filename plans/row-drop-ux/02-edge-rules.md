# Item 2 — Border edge rules (window borders vs work-area borders)

**Status: VERIFIED (2026-12-21)**

## Requirement

Measured on the window's borders against the work-area borders while dragging:

- window left on the left of the work area's side → **insert at the front of the row**.
- window right → **the end of the row**.
- window top → **a new row at the beginning**, window placed into it.
- window bottom → **a forced new row** for the dragged window.

## Measured current state (code reading)

`row_plan` (~1454) classifies with a mixed model:

- top/bottom: `blocked_edges` (clamp refusal) OR pointer-aim within `pad` of the work edge OR an
  explicit `new_row` action.
- left/right: `blocked_edges` only (the horizontal clamp-refusal signal), geometrically validated
  against the drawn rect; the aim is pulled onto the nearest band.
- `_drag_blocked_edges` is written per-motion by `PanelControl._note_blocked_drag_directions`
  (~176) and consumed here; it is a latched set the skill flags as reversal-fragile.

## Design (decisions D-3, D-4, D-5)

One positional basis for all four edges, read on the dragged window's **drawn rect**
(`display_rect`, falling back to `rect`) against the tiler work-area rect, tolerance
`pad = max(gap, 28)`:

| contact | rule |
| --- | --- |
| left  (`drawn.left  ≤ work.left  + pad`) | splice at FRONT of the aimed row |
| right (`drawn.right ≥ work.right - pad`) | splice at END of the aimed row |
| top   (`drawn.top   ≤ work.top   + pad`) | new row at BEGINNING (arrival-gated) |
| bottom(`drawn.bottom ≥ work.bottom - pad`) | forced new row at END (arrival-gated) |

- **Arrival gate (top/bottom, D-4):** fire only when the live border is at the edge AND the
  session-start border was not. Session start = `_drag_session_rects` / `_drag_session_zooms`
  (captured by `_ensure_drag_session` at first preview motion). No session (direct programmatic
  drop) → contact counts as arrived. This stops a flush top/bottom row from opening a new row on
  every nudge.
- **Precedence (D-5):** horizontal contact outranks vertical (corner → splice, never open a row).
  Tall box contacting top+bottom → nearer vertical edge wins.
- **Which row for left/right:** the band the aim's `y` falls in; when the window is pushed
  sideways (no band under the aim) pull the aim onto the nearest band's centre-y (keep the current
  pull-to-nearest behaviour).
- **Aim still owns** band membership, within-row order (drawn centres vs aim x), and the gap seam.
  Only *edge* classification moves to borders.
- The redundant `blocked_edges` geometric validation and its consumption in classification are
  removed; `_drag_blocked_edges` stays on the window (the panel still writes it for shear), but
  `row_plan` no longer reads it for edges. Explicit `new_row="top"/"bottom"` actions bypass
  classification unchanged.

## Changes

- `gui_do/layout/window_layout_handler.py` `row_plan`: replace the edge-classification block with
  the border-contact resolver (helper `_border_edge_intent(window, work, aim, pad)` returning
  `("left"|"right"|"top"|"bottom"|None, aimed_row_hint)`), arrival gate via session rects.
- New tests `tests/test_window_border_edge_rules.py` (drive `row_drop`/`arrange_windows_for_drop`
  with the window's drawn rect placed at each work-area edge, session established via one preview
  call first — the skill's probe order: open session from the pre-drag rect, move, drop):
  - left contact → `home[0] is dragged`; right contact → `home[-1] is dragged`.
  - top arrival → new row at index 0 holding the window; bottom arrival → new row at the end.
  - flush top row + nudge (no arrival) → joins the band, row count unchanged.
  - corner (top+left) → horizontal splice, no new row.
  - tall window contacting top+bottom → nearer edge decides.
  - reversal: push right, move back left, release → interior join, not end-splice.
- Existing modules that must stay green (re-pointed only if they pin the retired mixed model):
  `test_window_edge_drop.py`, `test_row_layout_adapter.py` (TestRowDropPolicy),
  `test_top_menu_bar_drop.py`, `test_border_padding_drop.py`, `test_window_layout_row_local_*.py`.
  **Sort each failure into re-derive (mechanism) / retire (retired action) / behaviour** per the
  lifecycle skill before touching a test.

## Gate

New module + the edge/drop modules above → full suite → `ruff check .` → typecheck gate → demo
exit 124 → intent audit (re-point LAY-033-family claims if the border basis retires a claim).

## Next action

Item 2 complete. Move to item 3 (`03-drop-indicator.md`): the visual drop indicator.

## Results (2026-12-21)

**Implementation** (`gui_do/layout/window_layout_handler.py`):

- `_border_edge_intent` (1465–1510): reads the dragged window's drawn border
  (`display_rect`, fallback `rect`) against the work-area rect with tolerance
  `pad = max(gap, 28) = 28`. Left/right return on contact alone (splice at the aimed
  row's ends); top/bottom pass the arrival gate. Horizontal contact outranks vertical
  (D-5); a box spanning both sides lets the aim's side pick; a box taller than the work
  area lets the nearer vertical edge decide by overshoot **magnitude** (signed gaps were
  a bug, fixed during execution: tie → top).
- `_edge_arrived` (1512–1534): the D-4 arrival gate — top/bottom fire only when the live
  border is at the edge AND the session-start border was not. No session (direct
  programmatic drop) → contact counts as arrived.
- Classification block reads `_border_edge_intent` instead of the latched
  `_drag_blocked_edges` set; the latch stays on the window (panel write path) and is
  cleared on commit. Join branch: `right → len(row)`, `left → 0`.

**New module:** `tests/test_window_border_edge_rules.py` — 177 lines, 8 tests
(self-contained harness; two-preview arrival recipe). 8/8 pass.

**Regression re-derives** (fixtures whose drag positions now touch work-area borders;
mechanisms confirmed by probes P1–P8, candidate fixes verified):

- `tests/test_row_management_invariants.py` sole-member removal: two-preview recipe —
  session starts away from the edge, then the window arrives at the bottom border.
- `tests/test_window_layout_vertical_budget.py` ×2: drag body moved to `(700, 300)` —
  off the borders → band join (pointer owns row/order).
- `tests/test_window_layout_row_local_preview.py` edge aim: body moved to `(200, 0)` —
  top-only contact → top row opens.
- `tests/test_border_padding_drop.py` off-screen pointer test: re-derived earlier with
  interior window `(700, 400, 400, 300)`.

**Stale-wording re-points** (pointer-only drop model retired):

- `gui_do/layout/window_layout_handler.py` module docstring + `arrange_windows_for_drop`
  docstring.
- `docs/intent/layout.md`: overview, LAY-033 claim re-pointed, 2026-12-20 pointer-only
  directive replaced by the 2026-12-21 border-contact directive.
- `docs/row_layout.md`: drop-semantics section (border contact, splice vs open, arrival
  gate) + Outcome summary.
- Test docstrings: `test_border_padding_drop.py`, `test_top_menu_bar_drop.py`,
  `test_window_layout_row_local_preview.py`.
- `gui_do/controls/composite/panel_control.py` aim comment re-pointed (pointer owns the
  aim; the edge gesture reads border contact).

**Gates:**

| Gate | Result |
| --- | --- |
| Affected modules (8) | 46 tests OK |
| Full suite | **4977 tests OK** (4969 baseline + 8 new) |
| `ruff check .` | clean (16× RUF059 + W292 fixed in the new module) |
| Typecheck gate (pinned mypy 2.5.0 venv) | OK: 450 at baseline |
| Demo headless | exit 124 |
| Intent audit | 22 files, 642 claims — ALL CHECKS PASSED |