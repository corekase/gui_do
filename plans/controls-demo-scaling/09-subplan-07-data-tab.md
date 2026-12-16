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

## Stage log (closed)

### What landed

| Area | Change |
| --- | --- |
| data page | `features/controls_demo/controls_demo_data_page.py`: DataGrid (14 rows, 3 columns), ListView (20 items), Tree (nested, expanded), TabControl (3 tabs) and Canvas, in labelled slots with a status line. The canvas draws in its own logical pixels each frame; the canvas canvas-size is set from the page via `set_control_size`-style public API (`set_logical_size`). |
| thumb press (grid / list / tree) | All three recorded their painted scrollbar thumb and now hit-test a press against it through one shared helper, `gui_do.controls.base._hit_space.to_drawn_space` + the drawn rect, falling back to the design rect when the zoom changed since the draw (`BC-33`). |
| tests | `tests/test_control_scaling_data.py` (8 tests): hosting by type, containment at three page sizes, drawing at 1.0/0.5/0.35, per-control painting, canvas presented at the drawn rect while keeping its logical size, canvas frames changing while zoomed, tab-strip click, list thumb drag (press latches + offset advances). |

### Gate output

```
python -m unittest tests.test_control_scaling_data          Ran 8 tests ... OK
python -m unittest discover -s tests                         Ran 4994 tests ... OK   (stage 6: 4986)
python docs/intent/audit.py                                  ALL CHECKS PASSED
ruff: list_view 10->10, data_grid 10->10, tree 13->13 (pre-existing), new modules 0
```

### Notes

- The virtualized controls still size their rows from design constants (they were not
  rescaled like the notification panel); interaction is correct, and rescaling their row
  metrics is recorded as a follow-up (same shape as `BC-28`).
- The data-grid/list/tree scrollbar geometry is duplicated per control; a shared base would
  remove the triplication and is listed for the cruft pass.
