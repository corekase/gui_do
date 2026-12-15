# Stage 2 — scaling core audit, probe harness, and the two "already supported" controls

Covers S-01..S-10 for the controls that already have scaling work (button, scrollbar, tab strip),
and delivers the harness every later stage uses.

## Scope

1. Audit the core against `01-scaling-core-spec.md`; record any gap as a row in this stage's log.
2. Build `tests/scaling_probe.py` (not collected by `unittest discover`; pattern is `test*.py`).
3. Prove / disprove PD-1, PD-2 (scrollbar), PD-3 (tab strip), PD-4 (slider), and the button cache
   churn (`BC-4`).
4. Remove the `pexlog`/`_debug_zoom_probe` tracer once the drag path is covered by a probe (D-5).

## Probe harness shape

```python
# tests/scaling_probe.py
def probe_window(theme, zoom, size=(600, 400), rect=(0, 0, 600, 400)): ...   # WindowControl + zoom
def scaled_canvas(window, theme, zoom): ...          # window._render_zoomed_canvas (real path)
def thumb_pixel_span(canvas, row, colour): ...       # pixel-level extents for drawn bands
def assert_rects_restored(testcase, window, snapshot): ...
def draw_twice_identical(testcase, window, theme, zoom): ...
def force_zoom_below_one(testcase, zoom): ...        # a probe at zoom 1.0 proves nothing
```

Rules baked into the harness:

- theme must be a real `ColorTheme` **with `title` (and any role the probe needs) registered** — a
  bare theme raises `unknown font role: 'title'`;
- `pygame.init()` + `pygame.display.set_mode((64, 64))` before constructing chrome controls
  (`convert_alpha` needs a display);
- a scrollbar/slider drag is driven through `handle_event` with a stub app exposing
  `pointer_capture.begin/end/is_owned_by`, `lock_rect`, `logical_pointer_pos`,
  `pointer_position_for`, `set_pointer_from_control`, `set_logical_pointer_position`,
  `sync_pointer_to_logical_position` — **after** one `draw`, because thumb geometry comes from
  `draw`;
- assert on ratios (`drawn / natural ≈ zoom`) rather than absolute pixels, ±1 px.

## Steps and gates

| Step | Change | Gate |
| --- | --- | --- |
| 2.1 | `tests/scaling_probe.py` + a smoke test that the harness itself reports `zoom < 1` and restores rects | `python -m unittest tests.test_control_scaling_harness` (new) |
| 2.2 | Scrollbar: red test for PD-1 (thumb drawn outside its track mid-drag at `z=0.5`), then fix `handle_rect` to derive from `offset`/model in current rect space | same module + `tests.test_canvas_viewport_scrollbar_slider` |
| 2.3 | Scrollbar: red test for PD-2 (thumb/track ratio at `z=0.25` matches `z=1.0` within 1 px), then resolve the floor through the factory | same |
| 2.4 | TabControl: PD-3 was fixed in stage 1 (strip resolves `_TAB_H`/`_TAB_PAD_H`, clamped to the rect). Verify with the probe, add the deep-zoom (0.25/0.35) cases, and confirm the strip is still hit-testable after a scaled draw | `tests.test_tab_scroll_arrow_frame_controls` |
| 2.5 | Slider: probe for PD-4; fix if confirmed | `tests.test_canvas_viewport_scrollbar_slider` |
| 2.6 | Button: measure rebuilds per frame in a zoomed redraw loop; key the visual cache per ratio (`BC-4`) | new assertion in the scaling harness module |
| 2.7 | Remove `pexlog` calls + `_debug_zoom_probe` from scrollbar/slider (D-5); decide whether `app/pointer_trace.py` stays | `grep -rn pexlog gui_do/` returns only the (possibly deleted) module |
| 2.8 | Add a **hit-space probe** to the harness: for every control with an interactive sub-element, click it at `z < 1` through the real dispatch path. PD-6/PD-7 are already fixed (tab bar, toolbar, breadcrumb, chip input) — the probe pins them as regressions and extends to any further control that caches sub-rects | harness module |
| 2.9 | Full gate | `unittest discover -s tests`; ruff delta on touched files |

## Acceptance

- Every PD in scope is either proven-and-fixed (red→green test kept) or disproven with the probe
  output quoted in the stage log.
- No control computes a scale factor by hand; `grep -rn "\* zoom\|/ zoom\|zoom)" gui_do/controls/`
  returns only the app/view_transform and window draw path.
- Stage log below is filled in with the before/after numbers.

## Risks

| Risk | Mitigation |
| --- | --- |
| Probe fits at `z = 1.0` and silently proves nothing | harness asserts `zoom < 1` inside every ratio check |
| Stub app missing a collaborator ends the probe at `AttributeError` | harness's stub implements the full pointer-capture surface listed above |
| Removing the tracer deletes the only diagnosis path for a later drag defect | fix + probe land in the same step; the tracer is re-addable via git history and the fix has a red test |
| Fixing `handle_rect` shifts what the drag anchor measures | anchor stays in window space; only the *drawn* pixel changes — assert both offset and drawn position |

## Stage log

_(filled when the stage closes)_
