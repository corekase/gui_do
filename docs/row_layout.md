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

- A window dropped with **its own edge touching the work-area edge** opens a **new row at that end**
   (top or bottom).
- A window dropped **inside a row's band, not touching the work-area edge**, **joins that row**.
  Order inside the row follows the drop's horizontal position.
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
5. **Retire the old solver** — delete the modules and the tests that pin their internals, keeping
   only behaviour-level tests that still describe the product.

   **Blocked on a test migration, measured.** Routing drops through `row_drop`
   (`WindowLayoutHandler.row_engine = True`) currently fails **22 behaviour tests**, all inside the
   shelf-packing drop policy's families:

   * gap drops — `test_gap_drop_isolates_even_when_it_would_fit_beside_row`,
     `test_gap_below_row_with_horizontal_room_stays_on_own_row`
   * per-drop drain — `test_drop_overflow_uses_the_same_drain_lifecycle`,
     `test_top_edge_drop_prefers_smaller_peer_zoom_over_drain`,
     `test_interior_drop_does_not_drain_scaled_peers`
   * nudge/idempotence — `test_nudging_a_window_keeps_the_grid`,
     `test_dropping_on_the_current_layout_does_not_restart_tweens`
   * edges and chrome — `test_pointer_over_task_bar_snaps_to_bottom`,
     `test_each_edge_drop_leaves_every_window_solved`,
     `test_genuinely_off_screen_uses_window_position_clamped`
   * focus/scale on drop — `test_drop_focuses_the_dragged_window_at_natural_size`,
     `test_window_grows_in_place_at_the_snapped_position`

   Each one asserts a rule the row model deliberately replaces (a gap drop that isolates, a drain
   triggered by a drop, a snap-to-slot for chrome), so they are replaced rather than repaired —
   re-derived against `row_drop`'s two rules. The flag stays off until that pass is done, so the
   suite never goes red in between.
