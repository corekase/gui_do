# Stage 7 — Composite tab

Panel, ScrollView, Splitter, Expander, OverlayPanel, DockWorkspacePanel, ErrorBoundary.

## Notes specific to this tab

| Control | What to watch |
| --- | --- |
| Panel | the container every page already uses: its hit-test/display-rect maths must stay correct when a page is inside a zoomed window (it wraps another control's window) |
| ScrollView | thumb drag via `_thumb_drag_lock`; the inner content offset and the thumb both live in the page's space |
| Splitter | divider thickness and drag delta are design pixels → resolve; drag must use event position |
| Expander | header height/arrow size; body height is a model value, not a pixel |
| OverlayPanel | trivial, but its overlay must draw above page siblings in draw order |
| DockWorkspacePanel | 4 font reads; dock strip metrics |
| ErrorBoundary | fallback text/box metrics |

## Steps

1. `controls_demo_pages.build_composite_page` with captions.
2. Nested case first: ScrollView holding a tall Label inside the page — the thumb drag is driven
   through the real event path at `zoom = 0.5`, asserting both `offset` and the drawn thumb.
3. Splitter drag driven the same way; assert both pane rects after release (not the drag frame).
4. Six-channel checklist for the rest.

## Acceptance

- Nested drag controls (ScrollView thumb, Splitter divider) latch and track at `zoom < 1`, with the
  drawn element inside its track/divider band.
- No page child rect escapes the page after two scaled draws.
- Expander/Dock/ErrorBoundary draw at `round(design * zoom)`.

## Risks

| Risk | Mitigation |
| --- | --- |
| ScrollView's inner content is laid out in its own space; a scaled draw could persist scaled child rects | containment assert after two draws (S-08) |
| Panel's window-picking path is exercised only with a real window child | include one nested window-backed panel case in the probe |

## Stage log (closed)

### What landed

| Area | Change |
| --- | --- |
| composite page | `features/controls_demo/controls_demo_composite_page.py`: Panel, ScrollView (holding a 24-line label), Splitter, Expander (with a body label), OverlayPanel, ErrorBoundary, in labelled slots with a status line. |
| scroll view press | `ScrollViewControl` records its painted y/x thumbs and the draw ratio, and hit-tests a press against **that** thumb (`to_drawn_space`, falling back to design geometry when the zoom changed since the draw) — its geometry uses design constants, so the painted thumb and its design twin diverge once the window is scaled (`BC-29`). |
| tests | `tests/test_control_scaling_composite.py` (9 tests): hosting by type, containment at three page sizes, nested children inside their containers, drawing at 1.0/0.5/0.35, per-control painting, two-scaled-draws stability, ScrollView thumb drag, Splitter drag, Expander toggle. |

### Gate output

```
python -m unittest tests.test_control_scaling_composite     Ran 9 tests ... OK
python -m unittest discover -s tests                         Ran 4984 tests ... OK   (stage 5: 4975)
python docs/intent/audit.py                                  ALL CHECKS PASSED
ruff: new modules clean; scroll_view_control 8->8 (pre-existing)
```

### Notes

- The scroll view's *visual* scrollbar is still built from design constants (thin bar
  proportions inside a scaled rect). Interaction is correct after `BC-29`; rescaling its
  geometry the way the notification panel was fixed (`BC-28`) is recorded as the follow-up.
- ErrorBoundary keeps its child in its own `children` list but does not set the child's
  `parent`; the page positions the child explicitly. Noted for the cruft pass.
- A row-table typo (`"panel"` instead of `"panel_inner"`) made the page add *itself* to its
  own panel and recursed; caught immediately by construction, fixed in the table.

## Post-close fixes (reported from the running demo)

- **Scroll view showed empty rows / trailing padding.** The demo declared
  `content_height=600` for a 24-line label that occupies ~432 design px, so the view had
  regions with no content. The page now derives content height from the text
  (`24 lines × 18 px`, label font pinned to 12 so lines fit the pitch).
- **Scrollbar dimensions did not track the zoom.** Width (12) and the 16 px handle floor were
  design constants used inside a canvas rect. `_scroll_metrics(theme)` resolves both per draw
  and the y/x helpers take an optional theme (design when absent = the event space).
  Measured: bar 12 / 6 / 4 px and handle bottom flush with the track at zoom 1.0 / 0.5 / 0.35.
- **Expander's expanded area did not scale.** The body extent is a design-pixel model value
  that animates; drawn raw it kept its design height inside a scaled control. It is now
  projected through the draw ratio (48 / 24 / 17 canvas px at 1.0 / 0.5 / 0.35).

**Follow-up:** the remaining blank bands came from `LabelControl` centring its text inside its
rect — a single tall label in a taller rect draws equal blank bands above and below. The page now
adds **one label per content row**, each exactly `_LINE_PITCH` tall, so nothing is centred into
padding and the content extent is exactly `rows × pitch`. Verified by sampling each visible row
band at zoom 1.0 / 0.5 / 0.35: zero empty bands at the start and at the end (`scroll_y` reaches
its maximum 342 in all three).

**Follow-up (scroll view gap at deep zoom):** the demo's rows were created at a fixed
400 px while the view is ~750 wide, so the empty band between the last row pixel and the
scrollbar was always there — visible only once the bar is drawn small against it. The page
now reflows each row to the *viewport* width (`view.rect.width - scrollbar`), and
`ScrollViewControl.set_child_content_rect(child, rect)` was added because content rects were
captured at `add()` time: a container had no way to resize a child afterwards. Verified:
`view.rect.right - scrollbar == row.rect.right` (gap 0) — both scale linearly, so the gap
stays 0 at every zoom.

**Follow-up (rows narrower than the band left of the bar):** the scroll view's *draw* built its
clip rect with `_viewport_w()` — no theme — so inside a scaled window it subtracted the **design**
bar width (12 px) from a canvas rect. At zoom 0.5 the clip was 363 px where the band left of the
bar is 375−6 = 369, i.e. a 6-px strip of content was clipped away and read as a gap between the
rows and the scrollbar. The draw now uses `_viewport_w(theme)` / `_viewport_h(theme)`, the same
metrics the bar is drawn with. Measured clip-vs-rows: 738/738, 369/369, 258/258 at zoom 1.0 / 0.5
/ 0.35 (1 px rounding at 0.25). Pinned by
`TestScrollViewViewportAtZoom::test_clip_covers_the_rows_at_every_zoom`.

**Follow-up (thumb size/position differed between full size and scaled):** the vertical handle was
measured as `vh_canvas² / content_height_design` — a canvas viewport divided by a design content
height — so the thumb was a *different fraction of its track* at every zoom (0.20 at 1.0, 0.10 at
0.5). Length, travel and offset are now computed in design units and projected **once** through
the draw ratio, for both bars. Measured (draw space): handle/track 0.200 / 0.200 / 0.194 at zoom
1.0 / 0.5 / 0.35, thumb flush with the track bottom at maximum scroll, inset 2 / 1 / 1 px. Pinned
by `TestScrollViewBarProportions::test_handle_fraction_matches_at_every_zoom`.
