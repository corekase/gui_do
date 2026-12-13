# 14 — Scale through the graphics pipeline (the only correct zoom)

## Correction

The render-zoom blit in subplan 12 renders a window's subtree into a canvas and scales the result.
That is not enough in this framework: the scene draws **all** nodes, so window children are also
drawn on their own pass at natural coordinates, and the blitted window shows scaled pixels while the
children behind it are still full size. Contents therefore do not scale, and window definitions cannot
express relative sizes at all — sizes are absolute pixels at every stage.

## Target model (as directed)

1. Window definitions carry **relative** sizes only. Their ratios are the layout's input.
2. One **scale** factor is chosen per fitted collection (workspace / whole desktop) so the collection
   fits the work area.
3. That scale is applied **in the graphics pipeline**: the graphics factory produces fonts, bitmaps,
   frames, chrome metrics and hit rects at `size * scale`; controls compute their internal layout from
   those scaled metrics. Hit-testing uses the same scaled geometry, so input needs no inverse mapping.
4. Windows are laid out at their scaled sizes; nothing is resized post-hoc and no surface is blitted
   scaled.

## Work breakdown

1. **Factory scale** — `BuiltInFactory(scale=...)`:
   - font sizes: every `fonts.get_font(...)` / `render_text(..., size=...)` call goes through a
     `resolve_size(px) -> round(px * scale)` helper;
   - bitmap builders (`draw_box_bitmap`, `draw_frame_bitmap`, arrow/checkbox/radio/window-control
     visualizers) take sizes from `resolve_size`;
   - `hit_rect` values in `InteractiveVisuals` scale with the same helper.
2. **Factory ownership** — the theme exposes a factory; add `theme.factory_for(scale)` returning a
   cached per-scale factory so a scene with several scales does not rebuild visuals every frame.
3. **WindowControl** — `titlebar_height`, `content_rect`, titlebar control sizes and `_fit_titlebar_height_to_font`
   consume the scaled factory instead of raw pixels; children draw with the same factory (they already
   receive `theme`, so the theme passed down carries the scale).
4. **Layout** — the tiler sets `window.render_scale`; window definitions declare base sizes; the
   solver computes `scale` per fitted collection from the *relative* sizes and the work area.
5. **Remove** the canvas blit (`_draw_zoomed`) and the offscreen path once (3) is proven, plus
   `WindowControl.zoom` if the factory scale replaces it.

## Verification

- Font pixel height, titlebar height, control hit rects and rendered text bounds all scale by the same
  factor (assert `round(base * scale)`), for `scale in (1.0, 0.75, 0.5)`.
- A click at the centre of a scaled window's titlebar button resolves to that button (no inverse
  mapping needed).
- Two windows defined 600×400 and 300×200 keep a 2:1 ratio at every scale.
- Scene draw produces each node exactly once (guards against the duplicate-draw that breaks the blit
  approach).

## Why not the current approach

The blit approach cannot fix duplicate drawing (the scene pass), cannot scale fonts inside controls,
and cannot make window definitions relative. It stays only as the interim `zoom_to_fit` path until
(1)–(4) land.

## Progress log

1. **Factory scale seam** — `BuiltInGraphicsFactory(theme, scale=…)` with
   `resolve_size(px) -> round(px * scale)`; chrome height resolves through it.
2. **Text + per-scale factories** — `render_text` scales its finished surface via `_scale_surface`;
   `ColorTheme.factory_for(scale)` caches one factory per scale and returns the app factory at 1.0.
3. **Scaled theme view** — `ColorTheme.scaled(scale)` returns a cached `ScaledThemeView` delegating
   palette/fonts and exposing `graphics_factory` at that scale; `WindowControl` draws its subtree with
   it.
4. **Geometry scaling** — `_draw_zoomed` now re-places every rect in the window subtree relative to
   the window origin, scaled by the zoom (`_subtree_rects` / `_scale_rects` / `_restore_rects`),
   draws into a **display-sized** canvas with the scaled theme, and blits without `smoothscale`.
   Text, chrome frames and bitmaps are rasterised at final size.

Verified on the demo (two draws in a row, to prove the restore is exact):

```
zoom 0.639   display (526, 44, 982, 568)   rect stable: True
titlebar (0,100,100)  body (0,150,150)      -- painted inside the scaled rect
suite 4796 OK
```

Earlier bug caught here: decrementing `self.rect` around `_translate_subtree` *and* restoring from
snapshots double-applied the origin, drifting the window by `origin` per draw. Fixed by deriving each
scaled rect from the snapshot (`(rect - origin) * zoom`) with no in-place translate at all.

## Control conversion ledger (end-to-end scaling)

One rule: **exactly one boundary maps coordinates.** Events are mapped by
`WindowControl.handle_event` into window-logical space; anything that must talk to the OS
(cursor sprite, pointer capture lock rects) converts back with
`app.screen_rect_for_control` / `app.set_pointer_from_control`.

| control | drawing | input | notes |
| --- | --- | --- | --- |
| `WindowControl` | subtree geometry × zoom, scaled factory theme | maps event pos/rel/raw_rel, restores after | verified |
| `CanvasControl` | logical buffer presented via `_scaled_canvas`, revision-keyed | receives logical pos | verified (redraw while scaled) |
| `ScrollbarControl` | track/handle from scaled factory | prefers `event.pos`, lock rect mapped | wheel works; **left-drag unverified** |
| `SliderControl` | scaled factory | capture lock rect mapped | pending in-app check |
| `_thumb_drag_lock` | n/a | lock rect + published pointer mapped by owner id | fixed this pass |
| Life pan (lock point) | n/a | lock point in screen space, relative deltas | verified fixed |

Closed root causes: double zoom on lock-point deltas; warp-after-recenter injecting motion
(recenter now off by default); capture lock rects authored in control space.

## Ledger additions

- **Focus hints must be transformed.** `focus/focus_visualizer.py` draws dashed hints at a
  node's `rect`; under render zoom that is window space and the hint lands away from its target.
  Fixed by mapping through `ViewTransform` (`transform_for(node)`), with windows themselves using
  `display_rect`. Any future overlay that outlines a node (drag outlines, accessibility rings,
  tooltips anchored to a rect) needs the same treatment — the rule is: *outline the drawn rect,
  never the model rect*.
- ~~Stale `_dirty` early-out in `UiNode.invalidate()`~~ — **fixed.** `invalidate()` no longer
  returns before walking up, so a child's invalidation always reaches its window, which maps it to
  the screen-space display rect. Verified: `slider.invalidate()` marks the zoomed window dirty. The
  per-frame blanket repaint in `_draw_zoomed` was removed as a result; zoomed windows are
  incrementally repainted again.

## Cache-key sweep (result)

Every control visual cache is keyed by the pixel size it was built for
(`_visual_size`, `_track_visuals_size`, `_handle_visuals_size`, `_chrome_size`,
`_frame_visual_size`). Under render zoom the drawn size changes with the scale, so the size key
already discriminates scales — two windows at different zooms never share a bitmap, and a bitmap
built for a pixel size is valid at that size regardless of which factory scale produced it.

The only place the scale must be part of the key explicitly is where the *factory* is cached rather
than the result — that already exists as `ColorTheme.factory_for(scale)`. No control needed its key
extended; the earlier concern was discharged by inspection rather than by churn.
