# Stage 1 — Committed geometry layer (inert)

## Goal

Derive per-row committed geometry (band top/height, shared scale, membership order) as a pure,
unit-tested helper. No behaviour change: the handler's drag output must be byte-identical after
this stage.

## Scope

1. Add `_DragRow` (members, band_top, band_height, scale) — plain data holder.
2. Add `WindowLayoutHandler._committed_row_geometry(windows, snapshot)`:
   - during an active drag session: derive from `_drag_session_rects` / `_drag_session_zooms`
     (D-1);
   - otherwise: derive from committed target rects (`_window_tiling_target_rect`, falling back to
     `display_rect` per `_layout_reference_rect`);
   - rows repaired against the visible window set first (reuse `_row_state_for` semantics);
   - band_top = min member top; band_bottom = max member top + round(natural_h × zoom);
     scale = member zoom (tolerance for tween residue — take the min member zoom, a row shares
     one scale).
3. Unit tests for the derivation: multi-row scene, mid-tween residue, single-row scene, empty-row
   repair, zoom-tolerance boundary.

## Out of scope

Any call site. `_committed_row_geometry` is not wired in until stage 2.

## Gate

```bash
export SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1
/usr/bin/python3 -m unittest tests.test_row_layout tests.test_row_layout_adapter \
  tests.test_window_layout_nudge_and_lower tests.test_window_edge_drop \
  tests.test_window_layout_visibility_and_drag_scale \
  tests.test_top_menu_bar_drop tests.test_border_padding_drop \
  tests.test_window_layout_z_order_stability
/usr/bin/python3 -m unittest discover -s tests
ruff check gui_do/layout/window_layout_handler.py tests/   # delta vs HEAD on touched files
```

Full suite must stay green (4940 + new derivation tests). Drag output unchanged — if any drag test
moves, the derivation is not inert; stop and fix before proceeding.

## Acceptance

- `_committed_row_geometry` returns bands/scales matching the committed layout for a seeded scene
  (verified via the engine's own `layout_rows` output on the same membership).
- Suite green; lint delta zero on touched files.
