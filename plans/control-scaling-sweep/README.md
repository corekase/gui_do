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
  - **S4 batch 2 — input/chrome/composite raw geometry ✅ DONE** (this pass):
    - Dropdown popup panel sizing composes display × zoom (`design_rows * zoom * app_display`);
      `tests/scaling_probe.scaled_theme` sets both display_scale and factory (production parity).
    - Range slider `_hit_radius` + themed cage/drag; spinner `_button_rects(theme)`.
    - Showcase label overlap: `place_control` sliced every slot with hardcoded design 18/4 while
      slots were sized at resolved 36/8. Fix: `ControlPlacementSpec.label_height/label_gap` stamped
      by the spec builders from `make_labeled_slot_height_fn`'s carried metrics; placement slices
      with the stamped values (`feature_lifecycle.py`, `control_spec.py`).
    - Showcase row padding: `showcase_data_helpers`/`showcase_basics_helpers` passed
      `resolve(24)` as the controls' `row_height` — a design-valued API the control resolves again
      at draw (4× design rows at 4K). Fix: pass design 24; the control resolves once.
    - Command palette chrome: border/selection borders `max(1, round(1 * draw_ratio(theme)))`,
      row text font resolved via the draw ratio (explicit `size=18` bypassed display scale),
      scene-pill inset resolved.
    - **Scrollbar event-path geometry**: press/drag/wheel/keyboard branches in tree/list_view/
      data_grid/notification called themeless geometry helpers. At scene level the themeless
      helpers treat the physical rect as design (design content "fits" the physical viewport), so
      the track vanished, `_max_scroll()` returned 0 (wheel dead, clamps zeroed the offset) and
      presses missed. Fix: theme threaded through `_scrollbar_rect/_scrollbar_handle_rect/
      _set_scroll_from_handle_top/_max_scroll/_clamp_scroll` (base + 4 controls), keyboard page
      rows and `scroll_to_item`/`select` take an optional theme, `_content_rect(theme)` subtracts
      the resolved bar width. Scroll_view: `_scrollbar_geometry(theme)`, themed drag setters,
      wheel step resolved. Notification: thumb ratio projects the design offset through
      `project_scroll_offset` (clamped — the thumb reaches the bar's end at every zoom);
      `_clamp_scroll(theme)` measures design travel against the design viewport.
    - **`_drawn_zoom` recording**: `to_drawn_space` compares against the *window* render zoom
      (`transform_for`); recording `draw_ratio(theme)` (= display × zoom) mismatched at scene
      level whenever display scale ≠ 1, so every press fell back to design geometry. Fix: controls
      whose hit fallback is themeless (tab, slider, scrollbar, list base, notification, scroll_view,
      property inspector) record `display_scale(self)`; controls whose hit path re-derives a
      theme-aware layout fallback (toolbar, breadcrumb, chip_input) keep `draw_ratio(theme)` —
      their fallback already serves a scene-level display scale, and the synthetic scaled-draw
      tests pin the zoom model (PD-8).
    - Slider press fallback resolves the thumb at the theme's ratio (`handle_rect(theme)`), so a
      press before/without a draw lands on the painted thumb at display scale ≠ 1.
    - Tests: `tests/test_control_display_scaling.py` +7 (scrollbar press/drag/wheel at display
      scale, slider fallback, notification thumb projection + design-travel clamp; red-then-green
      verified by reverting the base `_max_scroll` fix). Suite **5169 OK**; ruff clean.
  - **S4 batch 3 — remaining raw-geometry sites ✅ DONE**:
    - Tab strip: bottom/outer border hairlines resolve through the draw ratio
      (`tab_control.py`); the font fallback `_TAB_H // 2` is the themeless design
      estimate (correct contract, left as is).
    - text_input: `_H_PADDING` resolves via `_pad(theme)` at all nine sites (hit
      mapping, pixel mapping, scroll, clip, selection, text/placeholder/cursor
      blits) + hairline border; the font already scaled, the raw inset did not.
    - text_area: same `_pad/_vpad` treatment (hit mapping, pixel mapping, wrap
      width, draw blits/cursor/selection, border). Also fixed a latent crash:
      `_get_wrapped_lines_cached` reached for a nonexistent `self._default_theme`
      on first themeless access — it now falls back to a raw newline split
      (themeless contract) and callers with a theme pass it through.
    - property_inspector (PD-9 fixed): `_total_height/_viewport_height/
      _scrollbar_rect/_scrollbar_handle_rect/_clamp_scroll/_prop_at_y` take an
      optional theme; press/drag/wheel/row-select branches pass it. The design
      viewport is derived back from the ratio (mirrors the draw); the handle
      mirrors the draw's inset. Themeless forms keep the design-rect contract.
    - chip_input: `_CHIP_EDGE_PAD` (design px per its comment) resolves in
      `_chip_layout` and the draw's input-field anchor; hairline borders resolve.
      `_CHIP_GAP`/`_CHIP_CORNER` stay unscaled (commented as intentional).
    - rich_label: `_H_PAD`/`_V_PAD` resolve via `_pad/_vpad` (line x, wrap
      width, line y); `_x_for_line` takes the theme.
    - status_bar: separator/hairline widths, insets and separator spacing resolve
      through the draw ratio.
    - split_button popup: verified correct by construction (batch-2 pattern —
      panel sized `design * zoom * app_display`, list receives the design row
      height). No action.
    - Tests: `tests/test_control_display_scaling.py` +16 (tab borders, text input
      padding/border, text area padding/border, inspector scrollbar press/wheel +
      identity, chip edge pad, rich label line x, status bar separator/border —
      each scale + identity). Red-then-green verified per fix. Suite **5189 OK**;
      ruff clean; typecheck gate 448 (at baseline); docs examples resolve.
- **S5 — Close-out**: full suite, ruff, typecheck gate, docs-example verification, skill update.

## Defect ledger

- PD-5 (batch 1, **fixed in batch 2**): scrollbar drag cage geometry was themeless in
  tree/list_view/data_grid/notification. Fixed by threading the theme through the scrollbar
  geometry helpers and the drag setters; the notification thumb now projects through
  `project_scroll_offset`. Scroll_view drag geometry is themed likewise.
- PD-6 (batch 1, no action needed): wheel scroll steps use raw design row heights
  (`_scroll_offset -= wheel_delta * row_h`) — correct by construction: the offset model is design
  pixels, and the draw projects it. Not a defect. (Scroll_view's wheel step is now resolved
  through the theme — its content space is the rect space, not design.)
- PD-8 (batch 2, recorded not fixed): toolbar/breadcrumb/chip_input keep `draw_ratio(theme)`
  recording because their hit paths re-derive a theme-aware layout fallback; the synthetic
  scaled-draw tests (`test_control_hit_space_scaled.py`) pin that model with an identity window
  transform. A real zoomed window (transform ≠ 1) would match under either recording. Revisit if
  a production defect appears.
- PD-9 (batch 2, **fixed in batch 3**): property_inspector press/drag/wheel/row-select paths
  now take the theme; geometry helpers resolve through it (design viewport derived back from the
  ratio, mirroring the draw). Themeless forms keep the design-rect contract.
- PD-10 (batch 2, **fixed post-close-out**): scroll_view thumb proportion mixed rect-space content
  with the design viewport in `_scrollbar_y/x_handle_rect` (thumb ~half size at 4K scene). Fixed by
  computing the proportion entirely in rect space: the content is normalized by the window zoom
  (`display_scale(self)`; identity at scene level) and the offset denominator matches the scroll
  model's clamp in event space. The zoom pins stay green (fraction invariant at zoom ≠ 1); the 4K
  thumb is now 163px on a 280px viewport with 480px content (was the halved 80px).
- PD-11 (post-close-out, user-reported, **fixed**): `create_auto_sized_styled_label` pre-resolved
  `style_size` through the host virtual resolution and then set it as the label's `font_size` —
  a design-valued channel its `draw` resolves again via `resolve_design_size`. The title rendered
  at 4x on 4K (measured 3.94x the 1080p glyph height; user saw "twice as large"). Fixed by
  passing the design size and measuring the auto-size rect at the resolved size
  (`font_instance` renders explicit sizes verbatim). Pinned by
  `test_resolution_independence.py::test_screen_title_font_size_parity` +
  `test_screen_title_renders_at_2x_not_4x`.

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
- PD-12: Control font-size channels (`LabelControl.font_size`, spec `style_size`) hold **design**
  values; the control's draw resolves them exactly once. Builders that wire specs into controls
  must not pre-resolve those channels with the host virtual resolution — geometry placement
  (left/top/rect) resolves at the builder, font-size does not. Auto-size measurement that passes
  an explicit size to `font_instance` (verbatim channel) must resolve the design size first.
- PD-13 (user-reported 4K batch, **fixed**): `DockWorkspacePanel.handle_event` hit-tested the tab
  strip through the themeless `_tab_rects` while the draw resolved tab heights through the theme —
  at display scale the hit rects were the 32px design height over 64px painted tabs, so clicks on
  the bottom half of every tab missed ("dock workspace selection inconsistent at 4K"). Fixed by
  threading the event theme into the hit path; pinned by `TestDockWorkspacePanelAtDisplayScale`.
- PD-14 (user-reported 4K batch, **fixed**): the window tiler's chrome metrics — work-area padding,
  row gap, seam/edge activation pads, join minimum, release margin and the row drop-indicator strip
  thickness — were raw design pixels applied to physical band geometry. On a 4K session the
  insert-new-row hint painted at half size and settled/triggered at the wrong relative offset
  ("different sized insert-new-row indicators and perhaps positions"). Fixed by resolving the whole
  chrome family through the app theme's display scale (`_chrome`/`_chrome_scale`; identity for
  themeless stub apps, so the tiler tests stay byte-identical); pinned by
  `TestDropIndicatorAtDisplayScale`.
- PD-15 (user-reported 4K batch, **fixed**): the controls_demo data page pre-resolved design-valued
  control channels with the host virtual resolution — `row_height` (list/grid/tree) and
  `GridColumn.width` — which the controls then resolved again at draw, doubling the scale (rows
  painted at 4x the 1080p height at 4K). Fixed by passing design values (the controls resolve them
  once); slot rect heights stay resolved (rects are physical). Verified by the 4K hover probe
  (demo_list_view attr=24 drawn=48).
- PD-16 (user-reported 4K batch, **fixed**): `ScrollViewControl.handle_event` forwarded pointer
  events to embedded children without the theme, so the child mapped the pointer with DESIGN row
  heights over painted (resolved) rows — hover landed on the wrong item and the error grew with
  depth ("scroll view items not correctly hovered in 4K"). The embedded list's own hit path was
  correct; only the forwarding loop dropped the theme. Fixed by threading `theme` through the
  child-forward call; pinned by `TestScrollViewChildForwardThemeAtDisplayScale`.
- PD-17 (user-reported 4K batch, **fixed**): `MenuStripControl._strip_scale` is read from
  `app.virtual_resolution` at construction only; the controls_demo chrome tab builds the strip
  app-less, so `_strip_scale` stayed 1.0 and the flyout measured/painted at design pixels under a
  resolved bar ("menu strip control and submenus not correctly scaled in 4K"). Fixed by resolving
  the scale at call time (`_resolve_strip_scale(app)` prefers the live app's virtual resolution,
  falling back to the construction-time value); pinned by `TestMenuStripFlyoutScaleAtDisplayScale`.
- PD-18 (user-reported 4K batch, **fixed**): the controls_demo composite page pre-resolved
  `_LABEL_FONT_SIZE` with the host virtual resolution into `LabelControl.font_size` — a design
  channel the control resolves once at draw (PD-12 class) — so the draw resolved twice and the 4K
  scroll-row text painted at 4x the 1080p point size ("scroll view list items font is different in
  1080p than in 4K"). Fixed by assigning the design constant directly; row rects stay resolved
  (rects are physical). Pinned by `TestCompositePageFontChannelAtDisplayScale`.
- PD-19 (sweep-found, **fixed**): `ExpanderControl.body_height` is a design channel — the control's
  draw projects it once via `draw_ratio(theme)` ("the body extent is a design-pixel model value") —
  but both demo builders pre-resolved it with the host virtual resolution (`resolve_virtual_metric
  (host, 48)` / `resolve(50)`), so the draw resolved twice: the 4K body painted at 2x the intended
  height (192px/200px inside a 160px slot — header plus body overflowed into the next row). Fixed by
  assigning the design constants directly in both builders; pinned by
  `TestExpanderBodyChannelAtDisplayScale` (design-channel identity at 4K + single-projection check).
- PD-20 (sweep-found, **fixed**): the panel's drop-target hint paints chrome hairlines at raw design
  widths — outline `width=2 if inset else 1`, connector line `width=2`, tick `max(8, min(24, h))`
  (`panel_control._draw_drop_indicator` / `_draw_inset_gap_connector`). The tiler side resolved its
  strip thickness through `_chrome` (PD-14), but the paint side stayed raw: a 4K session drew the
  hint frame at half weight around resolved chrome. Fixed by resolving the outline weight, connector
  weight and tick bounds through `draw_ratio(theme)` (identity keeps the raw values byte-identical);
  pinned by `TestDropIndicatorHairlinesAtDisplayScale` (pixel-band probes on outline, inset outline,
  connector weight and tick extent at scale 1.0 vs 2.0).
- PD-21 (sweep-found, **fixed**): `ColorPickerControl._layout_rects` sliced the control's (physical)
  rect with raw design constants (`_HUE_W`/`_PREVIEW_H`/`_HEX_H`/`_PAD`/`_HEX_W`) and `handle_event`
  shared the same themeless layout — at display scale 2 the bottom strip stayed design-sized while
  the rect doubled, and the hit path missed the painted hex field. The demo builder also gave the
  picker a 30px design slot — smaller than the control's 48px design bottom strip, so the hex field
  overflowed into the next row at every resolution. Fixed by resolving the layout constants through
  `resolve_design_size(theme, ...)` (themeless keeps the design contract), threading the theme
  through `handle_event`, resolving the draw's cursor radii/strokes/borders/inset/corner radii, and
  raising the demo slot to 76px design; pinned by `TestColorPickerLayoutAtDisplayScale` (hex-field
  band 22 identity vs 44 at 4K + hit-mirrors-resolved-layout press).
- PD-22 (sweep-found, **fixed**): `SpinnerControl` painted raw design chrome — border `width=1`,
  corner radii 3/2, button insets `+1`/`-1` in `_button_rects`, text-clip gap 2. At display scale 2
  the frame stayed hairline-thin inside resolved chrome. Fixed by resolving the radii, border
  weight, button gap (new `_BTN_GAP` constant) and text gap through `resolve_design_size(theme, ...)`
  (draw and hit share `_button_rects(theme)`, so paint and hit stay consistent); pinned by
  `TestSpinnerHairlinesAtDisplayScale` (border band 1 vs 2).
- PD-23 (sweep-found, **fixed**): `RangeSliderControl` resolved its handle radius/track/corner but
  left the handle border circles and the focus ring at raw `width=1`. Fixed by resolving the stroke
  weight through `resolve_design_size(theme, 1)`; pinned by
  `TestRangeSliderFocusRingAtDisplayScale` (ring band 1 vs 2).
- PD-24 (sweep-found, **fixed** — behavior, not scaling): `DatePickerControl` painted its calendar
  inline in its own `draw` (the control's z-order position — later siblings covered it) and relied
  on dispatch order for outside-click dismissal, so a sibling consuming the click left the popup
  open; the field toggle also reopened the popup immediately after outside-click routing had
  dismissed it. Migrated the popup to an `OverlayManager` scene-level overlay: an
  `OverlayPanelControl` (opaque panel behind the contents — nothing that sat where the popup
  appears remains visible under it) hosts a new `DatePickerCalendarControl` anchored below the
  field, drawn/routed through the scaled theme (display × zoom) with `dismiss_on_outside_click` +
  `dismiss_on_escape` + `dismiss_on_focus_lost`. Selection inside dismisses; navigation modifies
  and keeps the popup active; the field toggle consumes the very click that dismissed it
  (dismiss-position match) instead of reopening. Popup geometry resolves from one authority
  (`_calendar_dims(fonts)`) shared by panel sizing, draw and hit. Pinned by
  `tests/test_date_picker_popup.py` (10 tests: registration, opaque top-most pixel probe,
  outside-click/ESC/field dismiss, selection, nav, reopen reset, 2x geometry + day hit).
- PD-25 (user-reported, **fixed**): the date picker's calendar-icon glyph painted at raw design
  size at every resolution — the 12×10 icon box, its tab/divider offsets (+3/+8/+11/+4), the -6
  centering, the 1px field/button hairlines, the 2px focus ring and the 6px text inset were all
  unpainted-resolved inside `draw`, so the icon stayed design-sized while the button around it
  doubled at 4K. All chrome metrics now resolve through `draw_ratio(theme)` (identity stays
  byte-exact); pinned by `TestDatePickerChromeAtDisplayScale` (icon bbox 12→24, border hairline
  1→2).
- PD-26 (**fixed**): the scrollbar's press path called the themeless `handle_rect()` /
  `_press_hits_handle(pointer)` — the pre-draw fallback resolved the thumb at design size while
  paint resolves `_MIN_THUMB_PX` through the factory, so a press over the painted thumb missed
  before the first draw. Now mirrors the slider's theme-aware pattern (`handle_rect(theme)`,
  `_press_hits_handle(pointer, theme=None)` with a theme-resolving fallback). Pinned by
  `TestScrollbarPressFallbackAtDisplayScale` (pre-draw 2x press over the painted thumb latches
  dragging; `_handle_length` 24 at scale 2).
- PD-27 (**fixed**): the notification panel's chrome hairlines were raw design inside `draw` —
  the 1px panel border, the 1px row separator, the 2px title/message gap and the 2px handle
  corner radius stayed design-sized at 4K while the geometry channels around them (metrics,
  projected scroll, theme-aware hit paths) were already resolved. Chrome metrics now resolve
  through `draw_ratio(theme)`; the separator draws at `bottom - hairline` with `width=hairline`
  so the resolved line stays inside the rect. Identity stays byte-identical. Pinned by
  `TestNotificationPanelChromeAtDisplayScale` (border band 2→4).
- PD-28 (**fixed**): the menu strip's bottom border hairline stayed raw design inside `draw` —
  the 1px line remained 1px while the bar doubled at 4K. Resolved through `draw_ratio(theme)`
  (drawn at `bottom - hairline` with `width=hairline`; identity byte-exact). Pinned by
  `TestMenuBarBottomHairlineAtDisplayScale` (bottom band 1→2). The menu bar's font channels were
  audited clean in the same pass: strip/entry fonts resolve through `scaled_size` → verbatim
  `font_instance`, and the three flyout min-width measurement helpers measure at design size
  intentionally — `_FlyoutPanel.measure` resolves `min_width * ratio` and measures text at the
  scaled point size (PD-15/PD-17 pattern).
- Panel drag logic (**investigated, clean — no change**): the drag is resolution-independent by
  design — `_grab_fraction` measures the grab against `display_rect` (the rect the renderer and
  titlebar hit-test share), the drag offset tracks live zoom via fraction × drawn size, and
  `_window_drag_limits` clamps in display space. The drop-indicator paint already resolves through
  `draw_ratio` (PD-20). `_drag_shear_gutter_px = 5` is an input-sensitivity threshold in physical
  space, not painted chrome — intentionally raw.
- PD-29 (user-reported, **fixed**): toast notifications were not scaled — `ToastManager`
  rendered the toast font at the raw design size 18 verbatim (an explicit size bypasses
  display scaling), and the layout/draw chrome (padding 16/10, title gap 6, min box 120×40,
  constructor width/margin/gap, corner radius 4, outline 2, text insets) were all raw design,
  so at 4K the toast box and text stayed design-sized. The font now resolves through
  `draw_ratio(theme)` (cache keyed on the resolved size — a first-draw-wins cache goes stale
  when the scale changes), and the layout + draw metrics resolve through the same ratio. The
  hit area shares the resolved layout with the draw, so a toast consumes events over its
  painted area at every scale; the themeless `_layout_toasts(font)` keeps the design contract.
  Pinned by `TestToastManagerScalingAtDisplayScale` (font 18→36, box 280→560, margin 16→32,
  event area follows the painted rect).
- PD-30 (residual scan, **fixed**): the virtualized-list family's chrome hairlines were raw
  design pixels. `DataGridControl.draw` painted the header right/bottom borders, the column
  separators and the row bottom borders (1px), the focus ring (2px) and the scrollbar-handle
  corner radius (2px) at raw widths, and `ScrollViewControl`/`ListViewControl`/`TreeControl`
  painted the scrollbar-handle corner radius at raw 2 — at 4K these stayed half-weight /
  sharp-cornered while every metric around them doubled (PD-20..27 class). The data grid now
  resolves `hairline = max(1, round(1 * ratio))` and `thick = max(1, round(2 * ratio))` through
  `draw_ratio(theme)` at every chrome site; the three list controls resolve the handle corner
  the same way. Identity stays byte-exact. Pinned by `TestDataGridChromeAtDisplayScale`
  (header-bottom + row-bottom hairline bands 1→2, focus-ring band 2→4).
- Residual scan — overlay chrome (out of the control-sweep scope; candidates for a follow-up
  pass, same defect class as the command palette / toast): `ShortcutHelpOverlay`
  (`_ShortcutHelpPanel.draw` + `_fit_rect_height_to_sections`) renders fonts 19/17/16 verbatim
  and lays out with raw design chrome (pad 20/12, chord column 260/360, col gap 28, line/section
  gaps, 1px divider); `FileDialogManager` draws a raw 24px title bar, 1px border, `_PAD` inset
  and fonts `_FONT_SIZE`/14 verbatim. Fixed in PD-31 (follow-up pass).
- PD-31 (user-approved follow-up, **fixed**): the two overlay chrome candidates from the residual
  scan, now in scope. `ShortcutHelpOverlay` rendered fonts 19/17/16 verbatim (explicit sizes
  bypass display scaling) and laid out with raw design chrome (pad 20/12, chord column 260/360,
  col gap 28, line/section gaps, 1px divider) inside a builder-resolved rect — at 4K the panel was
  correctly sized but its interior stayed design-sized ("help overlay not scaled"). The fonts and
  every chrome metric now resolve through `draw_ratio(theme)` from one resolver shared by `draw`
  and `_fit_rect_height_to_sections`, so the fitted height and the painted chrome agree; the
  app-less path keeps the design contract. `FileDialogManager` laid out its sub-controls from raw
  constants inside a physical 60%×70% rect and drew a raw 24px title bar, 1px border and fonts
  17/14 verbatim. The layout chrome now resolves through the app's display scale
  (`_dialog_chrome_scale`); the draw chrome (border hairline, title-bar height, fonts, text inset)
  through `draw_ratio(theme)`; the font caches key on the resolved size. Also fixed a latent
  layout defect: the breadcrumb started at `rect.y + _PAD` — inside the 24px title bar — so the
  layout now reserves the title-bar strip. Pinned by `tests/test_overlay_display_scaling.py`
  (fitted help-panel height grows at 2x; file-dialog breadcrumb/button/input bands resolve;
  breadcrumb below the title bar; title-bar band 24→48). Suite 5234 OK.
|- PD-32 (remaining-items scan after the 1080p/4K user confirmation, **fixed**): a full
  `pygame.draw.` scan of `gui_do/overlays` (55 sites) found two genuine raw-chrome sites — every
  other site was already resolved (PD-29/30/31). `_MenuOverlayPanelBase.draw` — shared by context
  menus and menu-bar flyouts — painted a 1px border, 8px separator inset, 3px shadow offset, 4px
  checkbox pad and 3px checkbox/scene insets at raw design while both callers already resolved the
  row geometry and font size through the display scale: at 4K the menus painted hairline chrome
  inside 2x geometry. The base now resolves every painted chrome value through `draw_ratio(theme)`,
  and `measure()` resolves its width insets (3/4/5/16) through the same ratio when a theme is
  present (themeless keeps the design contract, ratio 1.0). `ContextMenuManager.show` now measures
  with the panel's draw theme, so the measured font metrics match the paint — previously SysFont
  measured text while the theme font painted it. `_CommandPaletteListView.draw` reserved the
  scrollbar with a raw 12px and painted the handle at raw `border_radius=2`; it now uses the
  base's `_row_draw_width(theme)` / `_scrollbar_rect(theme)` / `_scrollbar_handle_rect(theme)` and
  resolves the handle corner through `draw_ratio`, matching `ListViewControl`. Identity stays
  byte-exact. Pinned by `TestMenuOverlayPanelChromeScaling` (border band 1→2, separator inset
  8→16) and `TestCommandPaletteScrollbarChromeScaling` (handle radius 2→4). Suite 5237 OK, ruff
  clean, typecheck 448 at baseline.
|- Tooltip finding (dead code, **no fix**): `TooltipManager.update`/`draw` are wired into no
  rendering pipeline — they are referenced only from their own docstring, and
  `register_tooltip_attr_specs` only calls `register()`. `draw` also reads `theme.surface` /
  `theme.outline`, which `ColorTheme` does not define, so it would `AttributeError` if ever
  called. Recorded here; if tooltips are revived, their chrome must be authored with resolved
  metrics and existing theme roles rather than raw design pixels.