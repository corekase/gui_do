# Item 3 — Visual drop indicator

**Status: VERIFIED (2026-12-21)**

## Requirement

While a window is dragged around the drop targets, graphically hint **where it will end up if the
drag is released** — the drop-target it is currently over.

## Measured current state (probe)

- No indicator/hint draw API on the tiler (`[m for m in dir(tiling) if 'indicator'/'hint' in m]`
  → `[]`).
- The preview plan (`_drag_preview_plan`, latched by `arrange_windows_during_drag` ~1829) already
  carries a target rect per window, including the dragged window's landing slot.
- `PanelControl.draw_window_phase` (~1479) is the desktop window draw loop; it receives `app` from
  the scene (`draw()` itself passes none — the indicator read must tolerate `app is None`).
- `FocusVisualizer._draw_dashed_rectangle` (~246) is the established dashed-rect pattern
  (`theme.highlight` = (238, 230, 0)); mirror it with a panel-local helper (D-6: no cross-tier
  import, no churn in focus_visualizer).

## Design (decisions D-6, D-7)

**Tiler side (owns the math):**
- New frozen dataclass `DropIndicator(rect: Rect, kind: str)` in `window_layout_handler.py`
  (`kind ∈ {"slot", "row"}`).
- Latch `self._drag_drop_indicator` during `arrange_windows_during_drag`, derived from the SAME
  preview plan the drop commits (parity: the indicator can never disagree with the landing):
  - join/reorder within a row → `kind="slot"`, rect = dragged window's plan rect rendered as a
    drawn rect (natural size × plan zoom, top-left anchored).
  - new row (top/bottom edge or gap) → `kind="row"`, rect = full work-area-width strip at the new
    row's band top with the new row's drawn height.
- Public read `drag_drop_indicator() -> DropIndicator | None` (None when no live session/plan).
- Clear in `reset_drag_preview` (runs at drag end, before the commit) so the hint dies with the
  gesture; the commit path is unaffected (it consumes `_drag_preview_plan`, not the indicator).

**Panel side (owns the draw):**
- `draw_window_phase` draws the indicator FIRST (under all windows — the preview moves peers live,
  so the target area is empty space) while `self._drag_window is not None` and
  `app.window_tiling.drag_drop_indicator()` returns one.
- Render: translucent fill + dashed outline in `theme.highlight`, via a panel-local
  `_draw_drop_indicator(surface, rect, theme)` helper mirroring the focus dashed-rect pattern
  (clip to the rect, dash 2 / gap 2 / line 1). Tolerate `theme is None` and `app is None`
  (existing draw tests pass `theme=None`).

## Changes

- `gui_do/layout/window_layout_handler.py`: `DropIndicator` dataclass, latch in
  `arrange_windows_during_drag`, `drag_drop_indicator()`, clear in `reset_drag_preview`.
- `gui_do/controls/composite/panel_control.py`: `_draw_drop_indicator` helper + draw call at the
  top of `draw_window_phase`.
- New tests `tests/test_window_drop_indicator.py`:
  - mid-drag (session + preview) → `drag_drop_indicator()` is not None; `kind="slot"` for an
    in-row join, rect equals the dragged window's plan drawn rect.
  - mid-drag over a top/bottom edge or a gap → `kind="row"`, rect spans the work width at the new
    row's band.
  - after `reset_drag_preview` → indicator is None.
  - parity: indicator rect == the rect the subsequent `arrange_windows_for_drop` commits the
    window to (drive preview → read indicator → drop → compare settled rect).
  - panel draw smoke: `draw_window_phase` with a real theme and a live session does not raise and
    blits the indicator (spy on `pygame.draw` or surface pixel change).

## Gate

New module → full suite → `ruff check .` → typecheck gate → demo exit 124.

## Next action

Item 3 complete. Move to item 4 (`04-insert-between-rows.md`).

## Results

**Verified 2026-12-21.**

**Handler (`gui_do/layout/window_layout_handler.py`):**
- `DropIndicator` frozen dataclass (`rect: Rect`, `kind: str` in `{"slot","row"}`), placed after `_LocalRowEntry`.
- `_drag_drop_indicator` instance state; `drag_drop_indicator()` public read; `_latch_drag_drop_indicator(window, rects, zooms, work)` helper.
- `arrange_windows_during_drag`: per-tick clear at the top (an early-out tick shows no stale hint) + latch once `_drag_preview_plan` is set.
- `reset_drag_preview`: clears the hint (it dies with the gesture; the commit consumes the plan latch, not the hint).
- Classification: `opens_row` = a preview row holding only the dragged window (a join always leaves it beside at least one member). Row -> full work-width strip at the row band; otherwise slot -> the window's drawn landing box (plan rect x zoom, top-left anchored).

**Panel (`gui_do/controls/composite/panel_control.py`):**
- `_draw_drop_indicator(surface, rect, theme)`: translucent SRCALPHA fill (alpha 70) + dashed outline (dash 2 / gap 2 / line 1) in `theme.highlight`, clipped to the rect; tolerates `theme is None`. Mirrors the focus visualizer's dashed-rect pattern (no cross-tier import).
- Draw call at the top of `draw_window_phase`, gated on `self._drag_window is not None and app is not None`, painted under every window; reads `app.window_tiling.drag_drop_indicator()` defensively via `getattr`.

**Tests (`tests/test_window_drop_indicator.py`, 10 tests):** slot join (kind + parity with the settled `display_rect`); top/bottom arrival (kind=row, strip spans the work width at the landing band); reset clears; per-tick recompute; disabled tiler shows none; panel draw smoke (blits highlight pixels; no indicator -> untouched; missing theme tolerated).

**Gate:**

| Gate | Result |
| --- | --- |
| Item module | 10 tests OK |
| Full suite | 4987 tests OK |
| `ruff check .` | clean (RUF059 + W292 fixed) |
| Typecheck (pinned mypy 2.5.0) | OK: 450 at baseline |
| Demo headless | exit 124 |
| Intent audit | 22 files, 642 claims — ALL CHECKS PASSED |