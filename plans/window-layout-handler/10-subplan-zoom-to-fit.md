# Subplan 10 — zoom-to-fit (uniform scale of the whole visible set)

## 1. Goal

Every visible window is on screen at once, at a uniform scale. The layout still produces one
non-overlapping row grid; when that grid is larger than the work area, the whole grid — positions
**and** sizes — is scaled by a single factor so it fits. Relative sizes are preserved exactly (every
window is multiplied by the same `s`), so the composition reads as a zoomed-out desktop rather than a
different layout.

Acceptance criteria:

1. After any tile (open, close, lower/raise, drop), every visible window's rect lies inside the work
   area (`work.contains(rect)` for each).
2. No two visible windows overlap.
3. `w_i / w_j` and `h_i / h_j` are unchanged from the window's natural size (uniform `s`).
4. `s <= 1` always; when the natural grid already fits, `s == 1` and sizes are the natural sizes.
5. Repeated solves do not compound the shrink (natural sizes are remembered, not re-derived from the
   scaled rect).
6. Drag, drop, nudge and lower semantics are unchanged; hit-testing uses the scaled (screen) rects.

## 2. Why layout-space scale (and not a render transform)

- `WindowControl.resize(width, height)` already reflows the window's content host and recomputes
  `titlebar_height`; `rect` is the single source of truth for drawing and hit-testing. Scaling rects
  needs no renderer or input-mapping changes.
- A true render-space zoom would require rendering the scene into an offscreen surface of the natural
  workspace size and blitting it scaled, plus inverse-mapping every pointer event. The renderer,
  features and theme all assume the surface is the screen, so that is a much larger and riskier change.
- Known limitation (documented, accepted): window chrome keeps its pixel metrics (titlebar height,
  fonts, button sizes) while the box shrinks, so a scaled window has a smaller content area. The
  demo's four windows at `s ≈ 0.64` stay usable; the 162×59 test window becomes very tight. This is
  the price of "everything visible" without a render transform, and it disappears once workspaces
  ship and the scale can return to 1 per workspace.

## 3. Design

```
natural solve (existing packer, natural sizes)
      -> grid bounding box (gw, gh)
      -> s = min(1, work.w / gw, work.h / gh)
      -> final rect = work origin + centring offset + (natural offset * s), size * s
```

- `shelf_packing.Layout` gains `sizes: dict[window, (w, h)]` (final, scaled) and `scale: float`.
  `placements` stays `window -> (x, y)`.
- `overflow` is the residual only when `s` is already 1.
- Natural sizes live on the window as `_window_layout_natural_size`, captured the first time the
  handler sees it; packing always uses natural sizes so scaling never feeds back into the packer.
- `_apply_placements` gains `sizes`: when a target size differs from the live size it calls
  `window.resize(w, h)` (guarded by `getattr`), then sets `topleft`. Positions animate as today;
  size changes snap (a tweened size would fight the window's content reflow).
- `WindowLayoutHandler.last_scale` exposes the factor; `last_overflow` keeps reporting a true
  overflow (non-zero only if a single window is larger than the work area even at `s == 1`).

## 4. Rules

| situation | result |
| --- | --- |
| natural grid fits | `s = 1`, natural sizes, centred as today |
| grid too tall/wide | `s < 1`, whole grid scaled and centred, no overflow |
| single window larger than work | `s = 1` (never upscale), clamped as today, `overflow > 0` |
| window hidden/shown | re-solve; `s` recomputed for the new visible set |
| drag / drop | peers keep scaled rects; the packer uses natural sizes; the dragged window keeps its live rect |
| nudge on own slot | no-op (unchanged) |
| lower | order changes, `s` recomputed |

## 5. Verification (executed)

```
suite            4808 OK   (incl. tests/test_window_layout_zoom_to_fit.py, 5 tests)
contract subset    23 OK
intent audit      22 files / 592 claims — ALL CHECKS PASSED
ruff              clean (handler, solver, zoom + nudge tests)
```

Demo (real `GuiDoDemo`, four windows, work area 1888×1048):

```
scale 0.64
non-menu  (412,  44, 104,  38)
systems   (526,  44, 982, 568)
life      (541, 623, 396, 435)
mandel    (947, 623, 432, 428)     -> every rect inside the work area, no overlaps
lower mandel -> refit, still all on screen
repeat identical drag -> byte-identical layout, nothing animating
```

Implementation notes fixed during the build: `WindowControl.resize` takes a **content** height (the
tiler passes `box_height - titlebar`), packing rects everywhere carry the **natural** size (live
rects are zoomed), preview and drop both solve in natural space and apply scaled sizes, and
`_placements_are_current` tolerates 1 px so rounding cannot nudge a repeated drop.

## 6. Risks / rollback

- Chrome metrics do not scale (see §2). If that is unacceptable, the follow-up is a render-space zoom
  (offscreen scene surface + scaled blit + input mapping) or workspaces.
- Rollback is local: `Layout.scale`/`sizes`, `_window_natural_size`, the `sizes` argument on
  `_apply_placements`, and the four scaling lines in `solve`.
