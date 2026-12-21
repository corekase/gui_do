# Row-drop UX: row invariants, border edge rules, drop indicator, insert-between-rows

Master plan. **This file is the resume anchor**: read the status board below, then the current
item's sub-plan file. Update the status board the moment an item's state changes (decided /
implemented / verified) — context compression can happen at any point, and every sub-plan file
plus this board is the entire recovery context.

## Why this plan

Four desktop UX decisions for the window row layout, in implementation order:

1. **Row management invariants** — minimum 1 row (may be empty); maximum rows = number of
   windows in the work area; closing a window that was the sole member of its row removes that
   row.
2. **Border edge rules** — edge classification is measured on the *window's drawn borders vs the
   work-area borders*: left → insert at the front of the row, right → the row's end, top → a new
   row at the beginning holding the window, bottom → a forced new row.
3. **Visual drop indicator** — while dragging, graphically hint the drop target the window will
   end up in if released.
4. **Insert-between-rows gesture** — add the between-rows insert to the gesture set with the
   item-3 indicator and a vertically padded hit area so the seam is easy to hit.

Order rationale: (1) is the state foundation, (2) defines the classification the indicator and
the gap gesture consume, (3) builds the indicator on the preview plan, (4) reuses (3) and the
gap logic touched in (2).

## Baseline (recorded before any edit, tree clean at 624d07a8)

- Suite: `Ran 4962 tests ... OK` (~11 s) — `/usr/bin/python3 -m unittest discover -s tests`
  with `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1`.
- Intent audit: `python docs/intent/audit.py` → `ALL CHECKS PASSED` (22 files, 642 claims).
- Demo headless: `timeout 4 /usr/bin/python3 gui_do_demo.py` → exit 124 (healthy).
- Probe (`~/.hermes/cache/scratch/probe_row_ux.py`, run with `PYTHONPATH=<repo>`):
  - Initial rows: `[['systems','life','mandel','other']]` (one row).
  - Bottom-edge drop of sole member `other` → two rows; hiding it → its row removed ✓.
  - Hiding ALL windows → `_row_rows` stays **stale** (holds all four hidden windows) ✗.
  - Fresh scene, no windows → `_row_rows = None`, `row_state_for([])` → `[]` ✗ (want `[[]]`).
  - No indicator/hint draw API on the tiler; preview plan does carry a per-window target rect.
  - Gap-insert logic exists (`row_plan`, `gap_hit = max(gap, 28)`), no indicator, thin padding.

## Ground rules

- Public entry points keep names and signatures: `arrange_windows`, `arrange_windows_during_drag`,
  `arrange_windows_for_drop`, `row_drop`, `row_plan`, `row_bands`, `reset_drag_preview`,
  `commit_row_layout`, `row_layout`, `row_state_for`. `PanelControl` calls them by name via
  `getattr`; the test tree does too.
- `gui_do/layout/row_layout.py` (pure engine) keeps its contract: `_clean` drops empty rows, the
  engine solves members-only. The **handler owns the state invariants** (min-1 row), not the engine.
- Aim = logical mouse position remains the sole drop coordinate for *band/gap/order* resolution
  (intent LAY-033); item 2 changes *edge* classification to window borders, not band aiming.
- Fixes live in the control/layout layer, never compensated in features or the demo.
- No version bump. Generated docs (`MANUAL.md`) drift is flagged, not hand-edited.
- Intent docs (`docs/intent/layout.md`) pin drop policy claims (LAY-033 etc.): claims that the
  change retires are re-pointed in the same change, and `python docs/intent/audit.py` runs green.
- Verification per item: item test module → full suite → `ruff check .` → `python tools/typecheck_gate.py`
  (mypy is installed on this host) → demo headless exit 124 → intent audit when docs touched.

## Status board

| # | Item | Sub-plan | Status | Verified by |
| --- | --- | --- | --- | --- |
| 1 | Row invariants (min 1 empty row, max = window count, close removes row) | `01-row-invariants.md` | **VERIFIED** | suite 4969 OK; ruff clean; typecheck 450@baseline; demo 124 |
| 2 | Border edge rules (left/right/top/bottom vs work area) | `02-edge-rules.md` | **VERIFIED** | suite 4977 OK; ruff clean; typecheck 450@baseline; demo 124; audit 642 claims |
| 3 | Visual drop indicator | `03-drop-indicator.md` | **VERIFIED** | suite 4987 OK; ruff clean; typecheck 450@baseline; demo 124; audit 642 claims |
| 4 | Insert-between-rows gesture + padded seam + indicator | `04-insert-between-rows.md` | **VERIFIED** | suite 4993 OK; ruff clean; typecheck 450@baseline; demo 124; audit 642 claims |
| 5 | Follow-up: boundary edge drops compress instead of joining — the aimed end row opens | D-10 in `00-decisions.md` | **VERIFIED** | suite 4996 OK; ruff clean; typecheck 450@baseline; demo 124; audit 644 claims |

**Current item:** none — the plan is complete, and follow-up item 5 (boundary-row compression) is
VERIFIED. **Next action:** nothing pending. Generated-doc drift (MANUAL.md/TUTORIAL.md) is flagged
for the `manual`/`guide` skills.

## Resume protocol (after context compression)

1. Read this file's status board → current item + next action.
2. Read that item's sub-plan file (it carries the measured anchors and the decision).
3. Re-run the probe (`/usr/bin/python3 ~/.hermes/cache/scratch/probe_row_ux.py` with
   `PYTHONPATH=<repo>` and the SDL dummy env vars) to confirm live state matches the plan's
   "measured" sections before editing — the probe is the ground truth, the plan is the map.
4. Environment: `/usr/bin/python3` (system python; pygame-ce 2.5.8 + numpy in user site),
   `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1`,
   `PYTHONPATH=/home/corekase/Dropbox/Code/gui_do` for scratch scripts.

## Key anchors (measured at plan time)

- `gui_do/layout/window_layout_handler.py` (~1980 lines):
  - `arrange_windows` ~945 — early-returns when no windows (stale-structure bug source).
  - `row_state_for` ~1036 — repairs structure; seeds `[]` for empty window set.
  - `row_plan` ~1454 — the whole drop classification: blocked-edge top/bottom + aim-pad top/bottom,
    blocked left/right, gap seam (`gap_hit = max(gap, 28)`), band join by aim.
  - `_commit_row_drop_local` ~1780 — commit consumes the latched preview plan.
  - `arrange_windows_during_drag` ~1829 — live preview; latches `_drag_preview_plan`.
  - `reset_drag_preview` ~1927 — clears session; latched rows/plan deliberately survive to commit.
- `gui_do/controls/composite/panel_control.py`:
  - Drag gesture: press ~1321 (titlebar), motion ~1154, release ~1296 → `end_window_drag` ~90.
  - `_note_blocked_drag_directions` ~176 (per-motion blocked set), `_preview_window_tiling_during_drag` ~293.
  - Draw: `draw_window_phase` ~1479 (gets `app` from the scene; `draw()` itself passes none).
- `gui_do/focus/focus_visualizer.py` `_draw_dashed_rectangle` ~246 — the dashed-rect draw pattern
  to mirror for the indicator (uses `theme.highlight` = (238, 230, 0)).
- Tests pinning current drop policy: `tests/test_row_layout_adapter.py` (TestRowDropPolicy),
  `tests/test_window_edge_drop.py`, `tests/test_window_layout_row_local_*.py`,
  `tests/test_window_layout_committed_geometry.py`, `tests/test_window_layout_vertical_budget.py`.