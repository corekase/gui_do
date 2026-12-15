# Scaling core — what one authority means, per channel

The core exists. This file states what it is, what it must cover, and what counts as a violation,
so every control stage can be checked against one document instead of re-deriving the rules.

## 1. Two authorities, no third

| Authority | Owns | Never does |
| --- | --- | --- |
| `gui_do/app/view_transform.py` (`ViewTransform`, `transform_for`, `IDENTITY`) + the `GuiApplication` converters built on it (`pointer_position_for`, `set_pointer_from_control`, `screen_rect_for_control`, `screen_rect_for_id`) | converting geometry between window space and screen space: points, deltas, rects, lock rects | resolve a pixel size |
| `ColorTheme.factory_for(ratio)` → `BuiltInGraphicsFactory(scale=…)` (`resolve_size(px)`, `fonts`, `render_text`) and the `ColorTheme.scaled(ratio)` / `fonts_for(ratio)` views | resolving every design-pixel size and font at a ratio; the scaled theme handed to `draw` | convert coordinates |

`WindowControl` owns the third piece — the *draw*: `zoom`, `display_rect`,
`_render_zoomed_canvas` (snapshot → `_scale_rects` → draw with `theme.scaled(zoom)` → restore),
with `_render_zoom_active` suppressing layout side effects for the duration.

## 2. How a control gets scaled without knowing it

During a zoomed draw the window passes `theme.scaled(zoom)` down as `theme`. Therefore inside
`draw(surface, theme)`:

- `theme.graphics_factory` is the per-ratio factory → `resolve_size(px)` is correct,
- `theme.fonts` is the `_ScaledFonts` facade → `get_font`/`font_instance`/`render_text` are
  correct,
- `theme.render_text(...)` is correct,
- `self.rect` is already the scaled rect.

A control that only reads `self.rect`, `theme.graphics_factory` and `theme.fonts` is scale-correct
by construction. **A control is non-conforming only where it bypasses one of these**: a design
literal in the draw path, a font built outside the facade, an asset blitted at its own size, a
pointer read from the host instead of the event, a press-time pixel used as draw geometry, or a
cache that ignores the ratio.

## 3. Requirements

- **S-01** Space conversions SHALL go through `ViewTransform`/the app converters. A control SHALL
  NOT compute `origin + (p - origin) * zoom` or `/ zoom` itself.
- **S-02** Every design-pixel size consumed inside `draw(...)` or a `build_*` called from `draw`
  SHALL be resolved by the factory for that draw (`resolve_size`), floors and minimums included.
- **S-03** Presenters and spec/definition code lay out in design space; they SHALL NOT read the
  live window zoom.
- **S-04** Text SHALL be rasterised at the resolved point size through the scaled font facade.
  A finished glyph surface SHALL NOT be `smoothscale`d to fake a scale.
- **S-05** Caller-supplied bitmaps/icons SHALL be presented at the drawn rect when their own size
  differs, cached per `(bitmap identity, target size)`.
- **S-06** Input: a control SHALL prefer the event position, and fall back to
  `app.pointer_position_for(self)` only when the event carries none. Drag controls SHALL keep the
  lock rect in owner space for their own maths and publish the mapped copy to
  `pointer_capture.begin`.
- **S-07** Gesture state: a value captured at press in window space SHALL NOT be used directly as
  a draw coordinate after the subtree is re-placed. Derive draw geometry from the model value in
  the current rect space.
- **S-08** The zoom transform is temporary: after `_render_zoomed_canvas` returns, every rect in
  the subtree SHALL be identical to its pre-draw value, and a second draw SHALL produce the same
  rects and scale.
- **S-09** Caches keyed on size alone SHALL be per-ratio (via the per-ratio factory instance) or
  SHALL include the ratio. A natural-size bitmap SHALL NEVER be reused for a scaled draw.
- **S-10** A control composites into its own backing surface (canvas, virtualized list) SHALL keep
  the backing at its logical size, present it scaled to the draw rect, and invalidate when the
  backing is redrawn.

## 4. Channels and their symptoms

| Channel | Seam | Symptom when missed |
| --- | --- | --- |
| geometry | factory `resolve_size`, frame/chrome metrics, hit rects | chrome/band short or thick while width scales |
| text | the scaled font facade | full-size glyphs inside a shrunk box |
| assets | drawn rect vs asset size | icon clipped to its top-left corner |
| input | window boundary mapping + `pointer_position_for` | clicks land beside the target; drag never latches |
| repaint | container display-rect invalidation | the moving element freezes |
| design constants | floors/paddings/minimums in the draw path | band stays design-thick while its width scales |
| gesture state | press-time pixel used as draw geometry | the thumb/handle jumps or leaves its track mid-drag |

## 5. Verification protocol (reused by every stage)

1. **Ratio probe, no screenshot**: for `z ∈ {1.0, 0.75, 0.5, 0.35}` (add 0.25 for thumb lengths),
   assert drawn geometry ≈ `round(natural * z)` within 1 px, and text surface ratio ≈ `z`.
2. **Force `z < 1`**: a probe that fits at `z = 1.0` proves nothing about scaling. Assert
   `scale < 1` in the output.
3. **Two draws**: draw twice and compare rects/scale — a wrong restore is stable for one frame.
4. **Containment**: every control rect after a scaled draw is contained in its container's
   natural rect (catches persisted re-placement).
5. **Interaction, not just geometry**: press/drag/release through the real event path, then assert
   both the model value and the drawn position after the draw.

Harness: `tests/scaling_probe.py` (not collected by `unittest discover`, whose pattern is
`test*.py`) — built in stage 2, imported by every per-control test module.
