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

## Stage log

_(filled when the stage closes)_
