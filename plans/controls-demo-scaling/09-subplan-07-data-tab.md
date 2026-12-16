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

### Post-close fix (row text did not scale)

The virtualized lists keyed their text cache on `(text, colour)` — no size — so the first
design-size surface was reused at every zoom and their text never shrank with the window
(`BC-35`). The cache now lives in `_VirtualizedScrollListBase._cached_text` keyed on the
rendered **point size** + text + colour, and grid/list/tree delegate to it. Measured text point
sizes: grid 18/9/6, list 18/9/6, tree 17/8/6 at zoom 1.0 / 0.5 / 0.35. Pinned by
`TestDataTextScales::test_text_point_size_follows_the_zoom`.

**Follow-up (fonts jumped between scales and full sizes):** the rows were painted at the design
height inside a canvas rect while the text scaled, so the label occupied a different fraction of
its row at each zoom. `_VirtualizedScrollListBase._draw_row_height(theme)` resolves the row height
for the draw and grid/list/tree use it for every painted row (hit-testing keeps design). Measured
(row_h / text pt): grid 22/18, 16/14, 11/9, 8/6; list 24/18, 18/14, 12/9, 8/6; tree 20/17, 15/13,
10/8, 7/6 at zoom 1.0/0.75/0.5/0.35. Pinned by `TestDataRowMetrics`.

**Follow-up (grid columns and end-of-scroll):** the grid painted columns at their design widths and
indexed the first visible row as `design_offset // canvas_row_height`, so at a ratio the columns had
different proportions and the scroll ran past the last row (blank rows). The draw now projects
column widths, header height and the scroll offset through the ratio before placing anything;
hit-testing keeps design geometry. Measured overshoot at end-of-scroll is the same fraction at every
zoom (≈2% of content), where before it grew with the ratio. List and tree paint through their own
helpers and keep design-proportioned bars — still logged as the remaining cleanup.

**Resolved by BC-40** — the bar geometry now lives only in the base; the measurements that
followed the close are kept for the record.

**Open defect (grid thumb length at depth):** after aligning the bar with the rows, the thumb's
*fraction of its track* still shrinks with the ratio — measured 0.256 / 0.195 / 0.143 at zoom
1.0 / 0.5 / 0.35 (design fraction 0.256). `_viewport_height(theme)` derives a design viewport but
the thumb length is still reaching a canvas-derived value, so the remaining fix is to compute the
thumb length and travel entirely in design units and project once (the pattern already used in
`ScrollViewControl`, BC-30). Alignment is fixed and the bar is grabbable; this length error is the
next item for the grid (and applies to list/tree too).

**Consolidated (BC-40):** the three copies of the scrollbar maths were replaced by one
implementation in `_VirtualizedScrollListBase`, with per-control hooks only where the layout
genuinely differs (`_row_area_top`, `_scroll_content_height`, `_MIN_HANDLE`, the list's
parent-scroll clamp). Verified: grid thumb/track 0.256 / 0.244 / 0.250 and list 0.200 / 0.200 /
0.200 at zoom 1.0 / 0.5 / 0.35; grid bar top == rows top at every zoom.

**Follow-up (blank rows past the end):** grid, list and tree each projected the design scroll
offset into the draw space on their own, and none clamped it to the content *as drawn* — the
second rounding let the offset pass the last row, painting blank rows while the scrollbar's model
still matched. The projection and clamp now live in
`_VirtualizedScrollListBase._scroll_draw_offset(...)`, used by all three. Pinned by
`TestDataScrollDoesNotOvershoot` (projected offset equals `rows·row_h − viewport` at end-of-scroll,
at 1.0/0.5/0.35).

**Follow-up (thumb not flush when scaled):** travel and thumb length were projected with two
independent roundings, so at full scroll the thumb could sit a pixel above the track's bottom in a
scaled window. The base now pins it: `top = track.bottom - height` at full scroll, `track.y` at
zero. Verified flush for grid/list/tree at zoom 1.0/0.75/0.5/0.35; pinned by
`TestScrollbarThumbStaysInItsTrack`.

**Follow-up (scaled drag could not reach the end):** `begin_thumb_drag` pre-mapped the pointer
cage into screen space, so the clamp rounded at the screen scale and the pointer converted back up
to 1/zoom px short of the track's end — the list stopped at 375 of 380 and the last row's text was
cut off. The cage now stays in owner space and the capture converts once per clamp via
`screen_rect_for` (BC-43). Reproduced in the real app at zoom 0.3587 (drag the grid's thumb, then
the list's): before `offset=375 / max=380`, after `offset=380 / max=380`.

**Follow-up (last row clipped with the thumb at the cage's bottom, reported twice):** two causes
stacked. (1) BC-43: the pointer cage was pre-mapped, so a scaled drag stopped short of the track
end (`375` of `380`). (2) BC-44: even at the model's end the drawn offset (`round(380·0.3587)=136`)
could not reveal the drawn content (`20 rows × 9 = 180` against a 36 px viewport, needing 144), so
the last row's text was still clipped by 8 px. Measured in the real app at zoom 0.3587 after
dragging the grid's thumb then the list's: before `offset 375/380`, `last row bottom 44 vs viewport
36`; after `offset 380/380`, `scroll_draw 144`, `last row bottom 36 vs viewport 36`, `clipped=False`.
Pinned by `TestLastRowIsRevealedAtEndOfScroll`.

**Correction (BC-43 was wrong; superseded by BC-45):** moving the cage into owner space and
mapping it lazily broke every thumb drag — `captured_pointer_pos` clamps the *screen* host pointer
against `capture.lock_rect`, so an owner-space cage dragged the cursor to the cage's control
coordinates once and left it stuck. Reverted to the pre-mapped screen cage + screen-space clamp,
and the end-reach shortfall is now handled where it actually lives: a 2 design px snap to `0`/`max`
in `_set_scroll_from_handle_top`. Real app, zoom 0.3587, after the revert: pointer path
`110→115→130→131→131→131` (grid) and `148→153→168→176→176→176` (list), capture cleared on release,
`offset 226/226` and `380/380`, drawn last-row bottom exactly at the viewport bottom.
