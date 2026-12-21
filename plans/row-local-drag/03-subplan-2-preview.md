# Stage 2 — Local drag preview + live rows (flag off)

## Goal

`arrange_windows_during_drag` reacts locally: only affected windows are placed; rows are added and
removed live in the preview. Gated behind `WindowLayoutHandler.local_row_drag = False` — default
behaviour unchanged this stage.

## Depends on

Stage 1 (`_committed_row_geometry`), Q1 answer for the new-row branch (D-3; recommendation
cap-to-fit with `min_zoom` floor).

## Scope

1. Add `local_row_drag = False` class attribute.
2. `row_bands(windows, work)`: measure from committed geometry when a drag session is active;
   keep the current `layout_rows` measurement otherwise (signature frozen; adapter tests call it
   directly).
3. `row_plan`: classification layer unchanged (edge/band/gap/horizontal-blocked, anchor resolved
   before removal, aim = pointer with body-centre fallback outside the work area, `pad = max(gap,
   28)`). Replace the geometry **application**: instead of `layout_rows` over all rows, build the
   local reaction per 01-specification.md and restrict placements to affected windows.
4. Live row add/remove in the preview structure (`_drag_preview_rows` latch keeps the same role:
   structure + geometry):
   - edge/gap aim → insert `[dragged]` band live; rows below shift by the band arithmetic
     (gap row: `max(0, band_bottom − next_row_top)`);
   - emptied source row → removed live; rows below shift up by its height + gap;
   - new-row height capped per D-3; below `min_zoom` floor → fall back to nearest-row join in the
     preview.
5. Dragged-window scale preview: within-row → zoom unchanged (no zoom tween); join → destination
   row scale; new row → new row scale. Keep grab-point anchoring
   (`_animate_dragged_zoom_at_grab`).
6. `_apply_placements`: unchanged machinery; the affected-only placement dict means untouched
   windows fire no tweens (S-I1). Stagger still applies within the affected set.

## New tests (stage 2, flag opted in per test)

- **Locality**: drag one window's preview within its row; assert every window outside the row keeps
  byte-equal committed rect and zoom, and `_window_tiling_animating` is False for them.
- **Within-row reorder**: cross a peer; row scale/band invariant; only x positions change
  (S-I2).
- **Join destination-only**: aim into another row; only that row rescales; rows below shift
  position-only; dragged window takes the destination scale (S-I3).
- **Live row creation**: edge aim → preview structure gains a row immediately; rows below shifted
  down (S-I8). Gap aim → row appears in the gap; gap absorbs slack before rows move.
- **Live row removal**: drag the sole member out of a row; preview structure loses the row live;
  rows below shift up.
- **Nudge no-op under local preview** (S-I7): small motion inside the committed slot → placements
  empty.

## Gate

```bash
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
/usr/bin/python3 -m unittest discover -s tests   # suite green with local_row_drag = False
ruff check gui_do/layout/ tests/
```

Suite green flag-off is the stage's contract: the new tests opt in explicitly (set
`handler.local_row_drag = True` in the test, mirroring how the adapter tests seed `_row_rows`).
Stop signal per `references/row-model.md`: if the flag-off failure count rises after this stage,
revert and re-read before proceeding.

## Acceptance

- Flag-off behaviour byte-identical to baseline (all 4940 tests green, no re-derivation needed).
- Flag-on tests pin S-I1, S-I2, S-I3, S-I7, S-I8.

## Implementation notes (landed 2026-12-20, 4954 tests OK)

- **What landed**: `local_row_drag` flag; `_plan_geometry` dispatch (flag on + preview only —
  the commit path keeps the engine solve until stage 3); `_local_row_geometry` (band matching,
  D-3 cap + nearest-row fallback, D-6 per-row eviction preview, D-8 source scale, contiguous
  restack, engine-mirrored strips); `row_bands` committed path under flag + session; the
  post-removal probe reads committed geometry under the flag (bands must not dance mid-gesture).
- **Gap arithmetic corrected** (D-9): the engine stacks rows contiguously, so a gap row shifts
  the rows below by the full `h + gap`; the subplan's `max(0, band_bottom − next_row_top)`
  applies only to non-contiguous committed spacing. Pinned by the gap test.
- **Latch caveat**: `_drag_preview_rows` is latched only on the non-anchor (probe) path —
  pre-existing flag-off behaviour, not touched here. Locality tests therefore assert
  observable preview geometry (peer rects/zooms), not the latch. Stage 3 must revisit latch
  parity for anchor-path drops (S-I4).
- **Aim semantics unchanged**: classification stays body-centre (current code); the
  pointer-aim question remains a stage-5 LAY-033 resolution.
- **D-8** (source row keeps committed scale) and **D-9** recorded in `00-decisions.md`.
- Tests: `tests/test_window_layout_row_local_preview.py` (8 tests, each opting in via
  `handler.local_row_drag = True`; fixtures settle through the engine first via `_seed`).
