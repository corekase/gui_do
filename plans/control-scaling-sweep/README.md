# Control scaling sweep — batch rollout of the resolution-independence scaling API

Goal: every control's geometry resolves through the established scaling authority so a 4K
session (display scale 2.0) renders the same layout as 1080p at 2× fidelity, and every
pygame-ce primitive has a coordinate-translating gui_do wrapper. Triggered by the user's
4K report: the menu bar scales, but the menu items inside the flyout do not.

## Baseline gates (recorded at plan time)

- Suite: `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1 /usr/bin/python3 -m unittest discover -s tests` → **5128 OK**.
- Lint: `ruff check .` → clean.
- Typecheck gate: pinned venv (`mypy==2.5.0 pygame-ce==2.5.8 numpy==2.5.5`) `tools/typecheck_gate.py` → **448 = baseline**.
- Interpreter: `/usr/bin/python3` (pygame-ce 2.5.8). Headless dummy drivers required.

## Inventory (scan-built, not from memory)

`scale_channel_scan.py gui_do/controls` (adapted channel patterns for this repo):
55 modules with classes. `resolve_design_size` adopters: **17/55**. Direct `pygame.draw.`
sites in controls: **147**. Direct text-render sites: **38**. Design-pixel literals
(`max(/min(` with 2-digit constant): 32.

Highest-risk modules by geometry/drag channel count:
`panel_control.py` (1387 ln, 169 drag), `scrollbar_control.py` (419, 36 drag),
`slider_control.py` (432, 36 drag), `range_slider_control.py` (349, 24 drag),
`scroll_view_control.py` (517, 17 drag), `date_picker_control.py` (435, 16 lit),
`menu_bar_control.py` (1012, 10 fonts), `notification_panel_control.py` (419, 13 fonts).

## Authorities (the single sources; never re-derive per site)

1. **Geometry**: `gui_do/theme/design_metrics.py::resolve_design_size(theme, pixels, *, minimum=1)`
   — routes a design-pixel constant through `theme.graphics_factory.resolve_size` (effective
   scale = display_scale × window ratio). Identity fallback when the theme carries no factory.
   Positions/offsets: `gui_do/app/virtual_resolution.py` resolvers.
2. **Pixel metrics / bitmaps**: the theme's graphics factory (`BuiltInGraphicsFactory.resolve_size`,
   `build_*` / `draw_*` methods) — effective scale = display_scale × ratio, applied exactly once.
3. **Text**: `FontManager.display_scale` (applied to unresolved sizes only; explicit sizes pass
   through). `_ScaledFonts.scaled_size` = design × zoom × display_scale.
4. **Drawing facade**: `gui_do/graphics/virtual_canvas.py::VirtualCanvas` — pygame-style names,
   virtual destinations resolved through the profile.

**Bypass rule each widget must satisfy:** inside a draw path, a control that reads its own rect,
the scaled factory and the scaled font facade is correct by construction; it is non-conforming
exactly where it uses a raw design constant for geometry that the font/factory channels scale.

## Confirmed defect class (the user's report, generalized)

A control computes layout geometry from **raw design constants** while its fonts/bitmaps scale
through FontManager/factory. At display scale ≠ 1 the geometry and text channels disagree:
text is 2× but rows/paddings stay 1×, so text overflows its row and hitboxes drift from paint.

Measured instances (menu family — the reported example):
- `_FlyoutPanel` / `_open_flyout`: `scale = display_scale(self)` is the **window render zoom**
  (1.0 for scene chrome), not the display scale → flyout rows/padding/min_width/font stay design
  size on 4K while the menu bar's height (`preferred_height(strip_scale)`) and entry text
  (`scaled_size`) scale. **This is the user's symptom.**
- `_FlyoutPanel.measure`: passes `font_size=cls._FONT_SIZE` unscaled → measures text at design
  size while the panel draws at `FONT_SIZE × ratio`.
- `_ContextMenuPanel` / `ContextMenuManager.show`: raw `_ITEM_HEIGHT=28`, `_FONT_SIZE=18` etc.
  with **no scale at all** — context menus never scale on any display.
- Cursor (`gui_do/app/renderer.py`): blitted at native size, hotspot unscaled — a graphic that
  must scale with output size (explicit user ask).
- `VirtualCanvas` coverage: `pygame.draw.flood_fill` has no wrapper (every other pygame-ce draw
  primitive is covered).

## Scope (user directive): ALL controls, batched, fix as much as possible in one go

Not a representative sample — the whole control tree (55 modules). Batch by subsystem, fix the
geometry channel wherever a raw design constant drives layout while the font/factory channels
scale, and land as much as possible in this pass. Suite stays green after every batch; each fix
gets a red-then-green regression test. Findings that cannot be fixed cleanly in this pass are
recorded in the defect ledger (PD-n) with the owning batch, never silently dropped.

## Stages (suite green after each; red-then-green test per fix)

- **S1 — Menu family** ✅ DONE: flyout composite scale (zoom × display scale), `measure` font
  scaling, context-menu scaling via `_context_menu_metrics(scale)`. Tests: `TestMenuDisplayScaling`
  (flyout rows 52, context menu 56 at display scale 2.0). Suite 5130 OK.
- **S2 — Cursor** ✅ DONE: renderer scales cursor surface + hotspot by display scale (cached per
  surface × scale; PD-3). Tests: `tests/test_renderer_cursor_scaling.py` (7 tests). Suite 5140 OK.
- **S3 — VirtualCanvas coverage** ✅ DONE: `flood_fill` wrapper with cross-build signature detection
  (pygame `(surface, color, start_pos)` vs pygame-ce `(dest, pos, color, ...)`); coverage-parity
  test pins every `pygame.draw` primitive to a canvas method. Tests: 3 new in `test_virtual_canvas.py`.
- **S4 — Control sweep (ALL controls, batched)**: shared probe harness + per-subsystem batches
  (chrome → composite → data → display → input). For every control, route raw design-constant
  geometry in the draw/layout path through `resolve_design_size(theme, px)` so geometry and text
  scale together. Highest drag/geometry count first. Defect ledger (PD-n) per finding.
  - **S4 batch 1 — virtualized list family ✅ DONE** (tree, list_view, data_grid, notification
    panel, command palette): hit paths divided physical pointers by design row heights and added
    the raw design scroll offset while the draw painted resolved rows (probe-confirmed: tree
    clicked painted row 0 selected row 1 at display scale 2.0). Fix: shared `hit_scroll_offset`
    projection (scene level mirrors the draw's `project_scroll_offset`; zoomed windows keep the
    raw offset because events arrive in natural space); grid header/resize-zone/column-offset hit
    rects resolved like the draw; grid resize drag divides the pointer delta by the draw ratio;
    notification click/hover sites now receive the theme. Tests: `tests/test_control_display_scaling.py`
    (12 tests, red-then-green). Suite 5152 OK.
  - **S4 batch 2 — input/chrome raw geometry**: pending (work list in the scan table below).
- **S5 — Close-out**: full suite, ruff, typecheck gate, docs-example verification, skill update.

## Defect ledger

- PD-5 (batch 1, recorded not fixed): scrollbar **drag cage** geometry in tree/list_view/data_grid/
  notification remains themeless (`_scrollbar_rect()`/`_scrollbar_handle_rect()` design rects feed
  `begin_thumb_drag` / `_set_scroll_from_handle_top`). Press detection already hit-tests the
  recorded drawn handle, and the zoom channel is fixed + tested; the display-scale drag math is
  approximate (clamp range mixes physical rect height with design thumb height). Follow-up:
  theme-aware drag geometry per control.
- PD-6 (batch 1, no action needed): wheel scroll steps use raw design row heights
  (`_scroll_offset -= wheel_delta * row_h`) — correct by construction: the offset model is design
  pixels, and the draw projects it. Not a defect.

## Decision log

- PD-1: Flyout scale composes window zoom × app display scale (not window zoom alone). The flyout
  is a scene-level overlay in screen space; its rows must be physical pixels matching the bar.
- PD-2: Context menus scale by the app display scale (manager has `self._app`).
- PD-3: Cursor scaling happens at blit time in the renderer (cached by surface id × scale), not at
  registration, so the fallback 12×12 cursor and loaded images scale uniformly.
- PD-4: `flood_fill` gets a VirtualCanvas wrapper for coverage parity; it resolves its start point.
- PD-7: Hit paths mirror the draw projection via `hit_scroll_offset` (one authority in
  `_virtualized_scroll_list_base`): scene level projects the design offset by the theme's draw
  ratio; zoomed windows keep the raw offset (events arrive in natural/window space, where the
  canvas projection cancels against the window transform); a missing theme means design space.
  Event space stays design — pinned by `test_control_scaling_data` (tree arrow width 8, design
  indent) and the zoom suite.