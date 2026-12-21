# Row layout — the replacement engine

Supersedes the shelf-packing solver (`window_grid.py`, `slot_drop.py`, `spatial_relations.py`) and
the page/drain/focus-column policies built on top of it (see `slot_drop_rewrite.md`, kept for history).

## Model

The layout is an **ordered list of rows**. A row is an ordered list of windows.

1. **A row scales its members to fit the work-area width.** For row members with natural widths
   `w_i` and `n` members: `scale = min(1, (work.width - gap*(n-1)) / Σ w_i)`. Every member of the row
   draws at that scale, so a row reads as a single strip of windows.
2. **A row's height is the tallest member at that scale.** Rows stack from the work-area top with
   `gap` between them. If the stacked height exceeds the work area, all rows shrink by the same
   vertical factor, so no row is ever pushed out of the work area.
3. **Eviction is per row, and only when the scale would go below `min_zoom`.** The least-recently
   focused member of that row is drained and the row is re-laid out; repeat until the row fits. No
   other row is touched, and no other row is drained.
3. **A row with no members is removed.** Rows are only ever created by a drop at an edge or by
   opening a window into an empty layout.

## Drop semantics (the whole policy)

- A window dropped with **its own border touching the work-area edge** classifies the gesture at
   that edge: **left/right contact splices** the window at the aimed row's head or end; **top/bottom
   contact opens a new row at that end** -- but only when the window *arrived* at that edge during
   the drag (a row band rests flush with the work-area edge by construction, so a nudge must not
   re-open a row).
- A window dropped **inside a row's band, without border contact**, **joins that row**. Order
   inside the row follows the drop coordinate's horizontal position among the members' drawn centres.
- The menu bar and task bar are **optional chrome**: their presence never changes which rows exist or
  where they are. The gesture is measured against the work area only, so an edge exists whether or
  not a bar is drawn there.
- The "top row is a special action-snap target" UX is **removed**. The top row is an ordinary row;
  nothing is pinned to it, and nothing prevents a second window from joining it.

## Salvaged

- `ViewTransform`, `display_rect` (top-left anchored, one transform), per-window `zoom` drawing.
- `_work_area_rect` / chrome measurement (menu bar and task panel geometry).
- `_apply_placements` (animated placement + zoom, with the visible-centre interpolation).
- The panel's drag mechanics: grab fraction, offset re-measured once per rescale, zoom-settle
  re-anchor, scaled-titlebar hit test.
- The drag preview entry point, kept as a thin adapter over the row engine.

## Discarded

`window_grid.py` (shelf packer, `fit_slots`, `fit_rects`, `insert_row`), `slot_drop.py`
(`resolve_intent`, `fit_intent`, compression ladder), `spatial_relations.py`, pages/workspaces,
drain-for-drop, focus-column and pin policies.

## Steps

1. **Pure row engine + tests** — `gui_do/layout/row_layout.py`: compute rects/zooms from rows,
   per-row eviction, add/remove row. No UI, no scene graph. (this step)
2. **Adapter** — the tiling builds `rows` from its current state and commits the engine's rects
   through the existing `_apply_placements`, keeping the animation behaviour.
3. **Drop policy** — edge vs in-row per the rules above, replacing `resolve_intent`.
4. **Eviction** — wire the least-recently-focused drain per row.
5. **Retire the old solver — done.** `window_grid.py`, `slot_drop.py`, `spatial_relations.py`
   and `shelf_packing.py` are deleted, along with the pages/workspaces/focus-column machinery,
   the `row_engine` flag, and ~160 tests that pinned the retired engine. The three entry points
   (`arrange_windows`, `arrange_windows_for_drop`, `arrange_windows_during_drag`) are row-only.

## Outcome

One engine, one path: rows are first-class, each scales its members to fit the work-area width,
rows stack and shrink together, a row that cannot fit drains its own least-recently-focused
member, and an emptied row disappears. `WindowLayoutHandler` is a thin adapter over
`row_layout`; the drop policy is border-contact edge gestures with pointer-owned aims (an edge
opens or splices a row, a band joins one); the action-snap UX is gone from double-click, focus
and the task bar.
