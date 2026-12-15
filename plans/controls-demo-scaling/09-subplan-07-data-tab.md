# Stage 9 — Data-bound tab

DataGrid, ListView, Tree, TabControl, Canvas.

## Notes specific to this tab

| Control | What to watch |
| --- | --- |
| DataGrid | virtualized: row height, header height and the scrollbar thumb are design pixels; `_thumb_drag_lock` drag; recycled rows must not reuse a natural-size bitmap (S-09) |
| ListView | same, plus the hover row band |
| Tree | same, plus indent-per-level (a design constant that must scale) |
| TabControl | PD-3 fix from stage 2 is verified *in a zoomed window here* (it is already the demo's own bar, so this is the second use site) |
| Canvas | S-10: logical buffer at design size, presented at the draw rect; presentation cache invalidated on buffer redraw |

## Steps

1. `controls_demo_pages.build_data_page` with captions; DataGrid/ListView/Tree get small in-memory
   data sets so scrolling and selection are real.
2. Canvas: draw a shape in the feature update, assert the presented surface equals the draw rect at
   `zoom < 1` and that consecutive scaled frames differ (animation not frozen).
3. Drag each scrollbar thumb at `zoom = 0.5` through the real event path.
3. Six-channel checklist for the rest.

## Acceptance

- Row/indent/header metrics resolve at the ratio (`round(design * zoom)` within 1 px).
- Thumb drags track at `zoom < 1`; the drawn thumb stays inside the track.
- Canvas draws at its logical size and presents at the draw rect; a redraw invalidates the
  presentation cache.

## Risks

| Risk | Mitigation |
| --- | --- |
| Virtualization caches row heights from the live rect, so a scaled draw changes the model | measure from `natural_*` design values; assert item count per page unchanged after a scaled draw |
| Canvas presentation cache keyed only on target size freezes after the first frame | revision-counter assertion (two frames differ) |

## Stage log

_(filled when the stage closes)_
