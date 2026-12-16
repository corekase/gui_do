---
name: gui-coordinate-spaces
description: "Diagnose and fix GUI geometry that breaks under render zoom or window animation: a control has a design frame and a painted frame, and every misdrawn or mis-clicked control is one value used in the wrong frame. Provides the frame-naming checklist, the shared-helper rules, the in-draw measurement recipe, and a symptom-to-frame lookup table."
disable-model-invocation: true
---
## Role

You are an agent diagnosing a control that renders or hit-tests incorrectly at a non-default scale
(window tiling zoom, render zoom) or while a container animates. Your default assumption is a
**frame error**, not a maths error: the code is almost always right about *what* it wants and wrong
about *which space* the value is in.

A control has at least two frames:

- **design** — its authored rect, its model (scroll offset, row height, tab strip height, pane
  geometry), and every pointer position delivered to `handle_event`;
- **painted** — what reaches the surface: render zoom, a window's open/close transition (which
  composites from a natural-size buffer scaled by `progress * zoom`), a shear/perspective pass.

Until you have named the frame of a value, treat its geometry as typeless.

## Operating Principles

1. Use the live repository as the source of truth; do not assume the scaling helper, the theme
   facade, or the transform module by name — read how the control under repair gets its values.
2. Keep the model in design units. Project only at the draw boundary, and only once.
3. Prefer one shared helper over per-call-site arithmetic. If two expressions must agree (bar and
   rows, thumb and track, hitbox and label), they evaluate one function.
4. Never call a fix done because the suite is green: measure at 1.0, 0.5, 0.35 and at least one
   fractional ratio such as 0.22, in the draw's own space.
5. Verify on every runtime the project supports (for example pygame and pygame-ce); driver
   behaviour differs between them.

## The three questions that resolve almost every case

1. **What space is `self.rect` in right now?** It flips. During `draw()` a scaled control holds the
   canvas rect; during event handling it holds the design rect. A multiplication by the ratio is only
   correct in the first case, a design constant read raw only in the second.
2. **Did the theme come from a scaled view?** A scaled theme means design constants must be resolved
   through it (`resolve_design_size(theme, x)` in this repo) and offsets projected once — never
   resolved *and* multiplied.
3. **Is there a smaller painted frame than `display_rect`?** Visibility transitions scale the whole
   window; shear transforms it. Anything drawn over a window (focus hint, handle, ghost) must map
   through that frame, not through the zoom alone.

## Rules

- **Project once, at the boundary.** Double projection is the most common defect: multiplying an
  already-canvas rect by the ratio collapses a viewport to one row, which reads as "one extra row"
  or "everything packed into a band".
- **Draw and hit-test share one function.** Provide a `*_for(theme=None)` pair: with a theme it
  returns the painted geometry, without one the design geometry. Hit-testing must divide by the row
  height the draw actually used.
- **Persist only design values.** A press-time pixel must never become draw geometry; store an anchor
  offset and recompute from the current frame.
- **Clip per item.** At small scale a label is wider than its column and taller than its row: clip
  each cell/row, or neighbours' text bleeds through.
- **Flush at the ends.** Pin travel to the extreme rather than deriving it from two independent
  roundings, and when scrolled to the end reveal the content's end *as drawn*
  (`rows * drawn_row_height - drawn_viewport`), not the projected model offset.
- **Caches key on rendered size.** Text/visual caches need `(text, colour, role, point_size, ratio)`;
  a size-blind key reuses the design-size bitmap at every zoom.
- **Overlays are their own frame.** A themed overlay must dispatch events with the same theme object
  its draw used, and hand child controls **design** metrics because the child will project them
  again. Anchor popups to the painted rect, not the design rect.
- **Visibility is inherited.** Dispatch must gate on the node *and every ancestor* being visible;
  otherwise a hidden window's widgets keep consuming clicks wherever they happen to overlap.
- **Registration-time pixel values are not design values.** A control handed already-scaled metrics
  will scale them again when it draws.

## Procedure

1. **Name the frames.** Annotate the offending expression `design:` / `canvas:`. Any expression mixing
   them is the bug; split it into a design value plus one projection.
2. **Measure, do not reason.** Capture the canvas rect *inside* the draw, then compare with the same
   quantity computed without a theme. See "Measuring" below.
- **Reproduce the failure first.** Revert or comment the fix, watch the assertion fail with the
   reported symptom, restore it. A test that cannot fail proves nothing.
4. **Fix at the shared helper, not at each call site**, then delete the duplicated per-control copies
   the helper replaces.
5. **Re-run the full suite on every supported runtime**, plus the contract/docs gates if the fix
   changes a documented guarantee.

## Measuring

```python
box = {}
original = control.draw

def recording(surface, theme):
    box["rect"] = Rect(control.rect)              # canvas rect, captured inside the draw
    box["value"] = control._some_geometry(theme)  # geometry as the draw computed it
    original(surface, theme)

control.draw = recording
try:
    app.draw()                                     # or the probe's windowed draw
finally:
    control.draw = original
```

A probe that reads geometry *after* the draw measures design space, because the draw restores rects.

## Synthetic input that behaves like a user

```python
process(MOUSEMOTION, pos=point)       # hover/press state
process(MOUSEBUTTONDOWN, button=1, pos=point)
process(MOUSEBUTTONUP, button=1, pos=point)
run_frames(10)                        # longer than any double-click interval
```

Clicking faster than a deferred/double-click interval measures the double-click path rather than the
control, and skipping the motion leaves hover-gated controls unresponsive.

## Symptom → frame lookup

| Symptom | Usual frame error | Measurement |
| --- | --- | --- |
| Rows/text packed into one band, header dominates, viewport ~1 row | canvas rect multiplied by the ratio again | `rect.h` vs `round(rect.h * ratio)` inside the draw |
| Extra/blank rows below the last item | offset projected without clamping to the drawn content, or a `+2` margin | `scroll_draw + drawn_viewport` vs `rows * drawn_row_h` |
| Last row clipped with the thumb at the end | travel and thumb length rounded independently | `thumb.bottom` vs `track.bottom` at full scroll |
| Highlight/row background stops short of the bar | design bar width subtracted from a canvas width | `row_width` vs `track.x - rect.x` inside the draw |
| Hitboxes drift further right the further you click | hitbox in canvas space while events arrive in design space (or a design padding inflating a scaled box) | entry rect vs drawn label origin from one call |
| Popup offset from its anchor, or items the wrong size | anchor in design space, or pre-scaled metrics handed to a control that projects again | painted rect of the anchor vs popup rect; child row height |
| Clicks select the wrong row in an overlay list | overlay dispatches with the scene theme while drawing with a scaled theme | hit-test divisor vs `_draw_row_height(theme)` |
| Icon/indicator stays full size while its row shrinks | module design constant read raw in `draw` | constant vs `resolve_design_size(theme, constant)` |
| Hint/overlay stays at the settled size while a window grows | zoom-only mapping; the window paints from a `progress * zoom` frame | window painted rect vs the hint rect per frame |
| A hidden or secondary window swallows clicks | dispatch/pointer gates read the node's own `visible` only | gate result for a node with a hidden ancestor |
| Drag stops short of the track end | cage/release clamped in a different space than the model | pointer at cage end vs `top == track.bottom - handle_h` |

## Diagnostics for input that is swallowed

- Instrument event consumption: wrap the propagation-stopping call with a stack print, and wrap child
  dispatch (container-level and scene-level) to log **who consumed**. A click consumed with no
  consumer logged means a container swallowed it.
- Print the scene's pointer-context query for the point; a result of "outside every window" lets
  feature-level handlers see the click before the widget does.
- Check every piece of state that can eat input: pointer capture owner, point lock, pending deferred
  click, swallowed-click latch, overlay dismissal.

## Pitfalls

- `getattr(node, "visible")` on the node alone: hidden parents still dispatch.
- Deferred/double-click handling holds a release for an interval; a probe clicking faster than that
  measures the double-click path.
- A real device that clamps a requested display size tells the truth; a headless/offscreen driver
  that clamps is an artefact.
- Equal-looking numbers can hide a frame error visible only at a fractional ratio.
- Copying an overlay's or popup's geometry from its design rect works at zoom 1.0 and nowhere else.
