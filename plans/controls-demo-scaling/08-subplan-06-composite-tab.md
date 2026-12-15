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

## Stage log

_(filled when the stage closes)_
