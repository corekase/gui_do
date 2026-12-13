# Subplan 12 — render-space zoom (contents must scale with the window)

## 1. Defect

Subplan 10 zooms by resizing the window box (`WindowControl.resize`) and letting the window lay its
children out inside the smaller content area. Fonts, bitmaps and child control sizes keep their pixel
metrics, so at `s ≈ 0.64` the box shrinks but the contents do not: text stays 14 px, canvases stay
full size and clip/overflow. Layout-space zoom can never be a true zoom.

## 2. What a real zoom needs

- **Window keeps its natural rect** for its own layout and its children's coordinates.
- A separate **display rect** = natural rect scaled by `zoom`, which the scene uses for drawing,
  hit-testing and clipping.
- **Draw:** render the window subtree at natural size into an offscreen surface, `smoothscale` it to
  the display size, blit at the display position.
- **Input:** every pointer event that targets the window is mapped
  `natural = rect.topleft + (screen - display.topleft) / zoom` before dispatch (and the same for
  drag deltas).
- **Tiler:** sets `window.zoom` instead of calling `resize`; placements become display-space
  positions, so `_solved_rects`, drop hit-testing and the overlap guard must use display rects.

## 3. Work breakdown

1. `WindowControl`: `zoom` attribute (default 1.0), `display_rect` property, draw path that renders to
   an offscreen surface and scales (reuse `WindowEffectScratchPad` for buffer pooling; do **not** build
   a second ad-hoc cache).
2. `app/scene.py`: use `display_rect` when present for draw culling, hit-testing and clipping.
3. `WindowControl` event entry points (`on_event_capture` / `handle_event` / titlebar drag hooks): map
   the pointer into natural space, including drag deltas.
4. `window_layout_handler`: replace `_resize_window` with `_set_window_zoom`; solved/overlap rects use
   display rects; keep `last_scale`.
5. Tests: at `zoom=0.5` a window's display rect is half its natural size; a click at the centre of the
   display rect reaches the same child as a click at the centre of the natural rect; text pixels are
   scaled (compare rendered surface bounds, not exact pixels); drags move the window by
   `delta / zoom` in display space.

## 3b. Cheaper variant found while scoping: one canvas, one transform

Per-window offscreen rendering (§3) means mapping input per window and touching every event entry
point. A single global transform is far less invasive:

- Tiler solves at **natural** size and reports the grid bounds plus `viewport_scale`/`viewport_offset`
  mapping the grid into the work area.
- `GuiApplication.draw` renders the scene into a cached offscreen canvas of grid size, then
  `smoothscale`s that canvas into the work area (inside the menu/task-panel chrome).
- Input: one inverse transform in the event pump (screen → canvas), applied to pointer positions and
  drag deltas; every control keeps working in canvas coordinates unchanged.

Blockers measured today: `Renderer.render()` fills the target surface with the theme background and
draws the whole scene (windows **and** the task panel), and `GuiApplication.draw()` then draws
features and transitions over the screen surface. So a canvas render needs (1) a windows-only draw
path or an accepted "scaled desktop including task panel", and (2) a per-frame cache to avoid
re-rendering the full canvas at 60 fps when nothing changed. That is the next work unit; it is why
this cannot be a one-pass change in the tiler alone.


The render path is the hottest and most shared code in the app; the offscreen render must not leak or
regress the visibility-transition and shear effects (both already intercept `draw`). This is a
multi-stage change and should land behind a flag (`window_render_zoom`) with the layout zoom kept as
the default until the render path is proven on the demo.

## 5. Interim state (measured)

`WindowLayoutHandler.zoom_to_fit` exists and defaults to **True** (today's behaviour). Setting it to
`False` makes the tiler solve with `min_scale = 1.0` — every fitted group goes to a workspace and the
window boxes keep their natural size, so contents render correctly.

Measured cost of flipping the default: **22 test failures** across `test_drag_top_overflow.py`,
`test_drag_top_overflow_menu_bar.py`, `test_drag_top_overflow_tall_side.py` and the concurrent/drop
modules. They all index `_last_solve_layers` by the dragged window, which breaks as soon as a set can
span two workspaces (`KeyError`), i.e. they encode the single-grid assumption. Flipping the default is
therefore a test migration, not a one-line switch: each of those tests must become workspace-aware
(assert within the dragged window's workspace instead of "the page").

So the choice is: land render-space zoom (§3) and keep one grid, or migrate those 22 tests and make
workspaces the primary overflow mechanism with natural-size windows. The current tree keeps the
single grid with box-only zoom so nothing is half-migrated.


## 6. Integration (executed)

The tiler now drives render zoom instead of resizing boxes:

- `_apply_placements(..., zoom=layout.scale)` → `WindowControl.zoom`; `sizes` is no longer passed, so
  windows keep their natural rect and lay out their contents once.
- `_full_window_rect` returns the **on-screen** geometry (`display_rect`, or `rect * zoom` for test
  doubles), so drop resolution, drag sessions, clamping and the overlap guard all work in screen space.
- Packing still uses natural sizes (`_natural_rect` / `_natural_size`), so zooming never feeds back
  into the row packer and repeated solves are stable.
- Test doubles and helpers now compare on-screen geometry (`_on_screen`, `_display`) instead of `rect`.

Verified on the real demo (three windows, work area 1888×1048):

```
scale 0.639   workspaces 1
systems_window   rect=(526,  44, 1536, 889)  zoom=0.639  display=(526,  44, 982, 568)
life_window      rect=(541, 623,  620, 681)  zoom=0.639  display=(541, 623, 396, 435)
mandelbrot       rect=(947, 623,  676, 669)  zoom=0.639  display=(947, 623, 432, 428)
draw: all zoomed windows rendered without error
```

Suite 4815 OK, contract 23 OK, ruff clean on the touched files.
