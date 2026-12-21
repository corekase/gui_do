# Specification: row-local drag reactions

## Glossary

- **Row** — an ordered strip of windows laid out side by side, sharing one scale and one vertical
  band.
- **Committed geometry** — a row's band (top, height) and scale as of the last commit, derived per
  D-1 from committed rects/zooms.
- **Drag session** — titlebar press to release; `_drag_session_rects` / `_drag_session_zooms`
  capture committed geometry at session start.
- **Affected rows** — the source row (if the window leaves it), the destination row, the new row
  (if created), and rows shifted vertically by an insert/remove.
- **Intent** — the aim classification: same-row reorder, join row k, new row (top/bottom/gap/
  append), horizontally-blocked reorder. Produced by the existing `row_plan` classification layer.

## Frozen contract (seams tests and `PanelControl` already use)

Entry points (names + signatures unchanged): `arrange_windows`, `arrange_windows_during_drag`,
`arrange_windows_for_drop`, `row_drop`, `row_plan`, `row_bands`, `reset_drag_preview`,
`commit_row_layout`, `row_layout`, `row_state_for`.

Private seams read/written outside the module (frozen — changing them changes the contract):

- `handler._row_rows` — row membership list (read by adapter/nudge/edge/visibility tests).
- `handler._drag_preview_rows` — latched preview slot; `panel_control.py` clears it on press
  (`:1339`) and reads it for preview state.
- `handler._work_area_rect(snapshot)`, `handler._scene_snapshot()` — called by tests.
- `handler.row_bands(windows, work)` — `(top, bottom, members)` per row; source becomes committed
  geometry under this plan (signature frozen).
- `panel_control._drawn_rect_for` / `_grab_fraction` — grab measured against `display_rect`.

Geometry authorities: window `rect` = natural size (cache `_window_layout_natural_size`),
`window.zoom` = render zoom, `display_rect` = on-screen box. Conversions go through
`app/view_transform.py`; the feature/control layer never hand-applies zoom (AGENTS.md: fixes belong
in the control, not the feature).

## Operations and geometric effects

| Op | Structural effect | Geometric effect |
| --- | --- | --- |
| Reorder within row | Splice dragged window into row order by aim x vs members' drawn centres | Row scale and band **invariant** (sum of widths unchanged); strip re-centres at the committed scale; only that row's members move horizontally; nothing else moves |
| Join row k | Remove from source row; insert into row k ordered by aim x | Row k rescales to `row_scale(members + dragged, work.width, gap)` (≤ 1.0); dragged window takes row k's scale; band height = tallest member drawn at the new scale; rows below k shift vertically by the band delta (position only); source row removed if empty (rows below shift up by its height + gap) |
| New row — edge (top/bottom) | Insert `[dragged]` at that end | New band = dragged natural height, capped to available vertical space, floor `min_zoom` (D-3); rows below shift down by height + gap; source row removed if empty |
| New row — gap | Insert `[dragged]` between the two bands at the aim | Band top = max(bottom of rows above aim) + gap; rows below shift by `max(0, band_bottom − next_row_top)` — the existing gap absorbs slack before rows move (gap-row band arithmetic, per `gui-window-lifecycle/references/row-model.md`); source row removed if empty |
| Row removal (source emptied) | Row disappears from the structure | Rows below shift up by the removed band height + gap; no scale change anywhere |
| Own-slot nudge | None | No-op: restore committed rects, no solve, no tween restart |

## Invariants

| # | Invariant | Pinning test |
| --- | --- | --- |
| S-I1 | During drag/preview, windows not in affected rows keep committed rect and zoom **byte-for-byte**; no tween fires for them | new locality tests (stage 2); re-derived far-drag test |
| S-I2 | Within-row reorder leaves row scale and band invariant; only x positions change | new within-row tests (stage 2) |
| S-I3 | After a join, every member of the destination row shares one scale (LAY-046) | `test_window_layout_visibility_and_drag_scale.py` (shared zoom ≤ 1e-3) |
| S-I4 | Drop commits exactly the previewed structure and geometry (LAY-049 parity) | `test_row_layout_adapter.py` drop-policy tests re-derived |
| S-I5 | Committed layout: no pairwise overlap of drawn boxes; every drawn box inside the work area (LAY-046) | `test_window_edge_drop.py`, `test_row_layout_adapter.py` |
| S-I6 | Drag never changes scene order (z-order is scene order; only explicit raise/lower reorders) | `test_window_layout_z_order_stability.py` |
| S-I7 | Nudge within the committed slot is a no-op: rects unchanged, no tween restart | `test_window_layout_nudge_and_lower.py` |
| S-I8 | Row creation/removal is visible **during** the preview (band appears/disappears live; rows below shift position-only) | new live-row tests (stage 2) |
| S-I9 | Repeating the same drop is a fixed point; unchanged placements start no tweens | `test_window_layout_nudge_and_lower.py` idempotence |

## Local reaction algorithm (stage 2/3 target shape)

```text
_committed_row_geometry(windows, snapshot) -> list[_DragRow]
    # _DragRow: members (ordered), band_top, band_height, scale
    # source: _drag_session_rects/_zooms during an active session;
    #         committed target rects otherwise (D-7 bootstrap falls back to layout_rows)
    # band_top    = min(member top)
    # band_bottom = max(member top + round(natural_h * zoom))
    # scale       = member zoom (a row shares one scale)

_local_row_reaction(rows, dragged, aim, work, gap, sizes, min_zoom):
    intent = classify(aim, rows, dragged)        # existing edge/band/gap/blocked layer
    source = row_of(rows, dragged)
    rest   = rows minus dragged

    SAME_ROW (incl. horizontally-blocked):
        splice into row order by aim x
        placements = that row's members, new x only (scale/band invariant)

    JOIN(k):
        scale   = row_scale(rest[k].members + [dragged], sizes, work.width, gap)
        height  = tallest member drawn at scale
        shift   = height - rest[k].band_height        # rows below k move by this, position only
        if scale < min_zoom: preview post-eviction structure (D-6)
        placements = row k members + dragged + shifted rows

    NEW_ROW(end):
        avail  = work.height - stack_height(rest) - gaps
        height = min(natural_h(dragged), avail)
        scale  = height / natural_h(dragged)
        if scale < min_zoom: fall back to JOIN(nearest row)   # D-3
        insert [dragged] at end; rows below shift down height + gap

    NEW_ROW(gap):
        band_top     = max(bottom of rows above aim) + gap
        shift_below  = max(0, (band_top + height) - next_row_top)
        insert; shift rows below by shift_below

    if rest[source] is empty: remove source row; rows below shift up its height + gap
    return (structure, placements restricted to affected windows)
```

`row_drop` commit path: prefer the latched `_drag_preview_rows` structure+geometry; otherwise run
`_local_row_reaction` with commit intent. Drain (LAY-034) stays at commit via
`app.close_window_for_layout_drain`. `_apply_placements` keeps its change detection (S-I9) and its
deliberate lack of target clamping; tweens fire only for windows whose rect or zoom actually
changed.

## Edge cases

- Dragged window is the sole member of its row and the aim stays inside its own band → the row is
  re-created at that band (the user aims at that space), scale from `row_scale` of the single
  member.
- Source row emptied while the aim was inside its (now vacated) band → same as above: re-create,
  do not force a join elsewhere.
- Pointer outside the work area → the pointer is still the coordinate (LAY-033, 2026-12-20
  directive D-10): within the edge pad it opens a row at that end, otherwise it joins by band;
  the body centre is never consulted (the earlier body-centre fallback is superseded;
  chrome/padding drop tests re-derived).
- Single-row layout: within-row reorder works; edge aim opens a new row (nothing else to join).
- Direct `row_drop` without a prior drag (tests): D-7 bootstrap — canonical solve once, then
  local reaction.
- Destination join scale below `min_zoom`: preview shows post-eviction structure (D-6); commit
  drains via the existing path.

## Non-goals

- No change to `layout_rows`, open/close/visibility reflow, workspaces, focus history wiring,
  `PanelControl` gesture handling, or the tween machinery beyond which windows it animates.
- No fix for the `_record_focus` gap or the ignored `promoted/demoted/pin_first_row` parameters
  (recorded in 00-decisions.md observations).
- No `MANUAL.md`/`README.md`/`TUTORIAL.md` hand edits (generated docs; drift flagged in stage 5).
