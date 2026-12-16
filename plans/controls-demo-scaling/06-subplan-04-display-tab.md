# Stage 6 — Display tab

Eight display controls: Image, AnimatedImage, Label, RichLabel, ProgressBar, Breadcrumb, ArrowBox,
Frame.

## Notes specific to this tab

| Control | What to watch |
| --- | --- |
| Image / AnimatedImage | asset channel (S-05): must present the bitmap at the drawn rect and cache per `(identity, size)`; animated frames must keep advancing while zoomed (S-10 v. repaint) |
| Label / RichLabel | text channel (S-04): ratio of `font_instance().line_height` vs base must track zoom; RichLabel's spans must not re-render at natural size |
| ProgressBar | pure geometry: its bar insets and the indeterminate tick are design pixels → `resolve_size` |
| Breadcrumb | chevron geometry + separators are design literals; separators must shrink with the row height |
| ArrowBox | arrow polygon points: confirm they derive from the control rect, not from a module constant |
| Frame | frame bitmap drawn at the rect (should already be correct) |

## Steps

1. `controls_demo_pages.build_display_page` with captions; AnimatedImage driven by the demo's
   frame timer so it actually animates.
2. Per-control six-channel checklist; ratio probe row per control in
   `tests/test_control_scaling_display.py`.
2. Gate per control: `python -m unittest tests.test_control_scaling_display`.

## Acceptance

- Every image/animated-image control presents at the drawn rect at `zoom ∈ {1.0, 0.5, 0.35}`
  (assert the presented surface size equals `round(rect.size)`).
- Text ratios track zoom within 1 px.
- ProgressBar/Breadcrumb/ArrowBox contain no unresolved design literal in the draw path.

## Risks

| Risk | Mitigation |
| --- | --- |
| AnimatedImage is updated by the feature, not the window; a zoomed draw could freeze it | probe two consecutive scaled frames and assert the presented pixels changed |
| Caching the scaled copy per target size freezes the view (revision counter missing) | assert a buffer redraw invalidates the presentation cache |

## Stage log (closed)

### What landed

| Area | Change |
| --- | --- |
| display page | `features/controls_demo/controls_demo_display_page.py`: Label, RichLabel, Image, AnimatedImage, ProgressBar, an indeterminate ProgressBar, Breadcrumb, ArrowBox and Frame in labelled slots, two columns wide with a status line. Bitmaps are generated in-module (no asset on disk), so the page is self-contained. |
| per-frame work | `ControlsDemoPage.update(dt)` hook + `ControlsDemoPresenter.after_update(dt)` ticks every page, so the animated image and the indeterminate bar advance while the window is scaled. |
| image construction | `ImageControl._load_image` no longer calls `convert_alpha()` on a caller-supplied surface when no display exists (headless construction used to raise). |
| harness | `probe.draw` now draws onto a surface big enough to contain the window at its display position. A display-sized surface clipped everything below/right of the window origin, which a probe then read as "control not painted". |
| tests | `tests/test_control_scaling_display.py` (9 tests): hosting, containment at three page sizes, drawing at 1.0/0.5/0.35, label text ratio, image presented at the drawn rect, animated frames *change* while zoomed (compared by bytes, not pixel counts), progress bar/frame painting, breadcrumb and arrow-box clicks. |

### Gate output

```
python -m unittest tests.test_control_scaling_display      Ran 9 tests ... OK
python -m unittest discover -s tests                        Ran 4960 tests ... OK   (stage 3: 4950)
python docs/intent/audit.py                                 ALL CHECKS PASSED
ruff: new modules clean; image_control 0->0
```

Real application, headless, Display tab at zoom 0.3587: 9 controls hosted; the animated
image's painted bytes change across ticks; breadcrumb click → `Display status: breadcrumb
Home`; arrow box click → `Display status: arrow box activated`.

### Notes

- The animated image needed no new scaling code: it scales the current frame to its draw
  rect and keys that cache on the frame *identity*, which changes per animation step.
- Two probe bugs (not product bugs) were found and fixed while wiring this stage: measuring
  a band captured from a *later* draw, and pressing with screen coordinates where the
  control expects window space.
