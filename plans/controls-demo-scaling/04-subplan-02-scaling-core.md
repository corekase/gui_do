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

## Stage log (closed)

### What landed

| Step | Result |
| --- | --- |
| 2.1 | `tests/scaling_probe.py` — real-window draw, canvas↔window mapping, gesture stubs, `ensure_display()` (a later module quits the display; probes re-arm it), zoom guard, rect-restore and draw-twice assertions. Smoke-tested by `tests/test_scaling_probe_harness.py` (7 tests). |
| 2.2 | **PD-1 fixed** (`BC-1`): scrollbar `handle_rect(theme)` always derives the thumb from `offset` in the current rect space. Red proof at zoom 0.5 before the fix: thumb `(220, 100, 80, 9)` outside track `(0, 100, 200, 9)`. |
| 2.3 | **PD-2 fixed** (`BC-2`): the thumb floor is `resolve_design_size(theme, _MIN_THUMB_PX)` per draw. Thumb/track ratio at zoom 1.0 vs 0.25 was `0.06` vs `0.12`; now equal. |
| 2.4 | **PD-3 verified** (fixed in stage 1): new deep-zoom tests at 0.35/0.25 assert the drawn row height, the clamped strip and that a click after a deep-zoom draw still selects the painted tab. |
| 2.5 | **PD-4 disproved** — the slider already derives its thumb from `value`. A different defect surfaced instead (`BC-11`): `handle_size` (16 design px) was returned raw, so at zoom 0.5 the thumb was 16 px wide inside a 9 px track. Resolved through the factory; `tests/test_slider_scaling.py` (4 tests) pins thumb width ≈ `round(16 * zoom)`, containment and a zoomed drag. |
| 2.6 | **BC-4 landed**: the button's visual cache key includes the draw ratio and keeps up to 8 sets, so a window that alternates native/zoomed frames no longer rebuilds every button every frame (`tests/test_button_visual_cache_scaling.py`, 3 tests: rebuild count stable across alternating draws, label change rebuilds, cache bounded). |
| 2.7 | **PD-5 done**: `pexlog` blocks and the `_debug_zoom_probe` getattr are gone from scrollbar and slider, along with the now-dead `_drag_handle_axis_pixel` state (removed from `_AxisDragControlBase` too). `app/pointer_trace.py` stays: `window_control`, `pointer_capture` and `_thumb_drag_lock` still use it as an env-gated tracer. |
| 2.8 | **Class gate** (`tests/test_control_hit_space_probe.py`): the probe found that toolbar / breadcrumb / chip input still hit their *design* layout while the window paints a scaled one — the deeper form of PD-6/PD-7. Fixed with a shared `gui_do/controls/base/_hit_space.py` (`draw_ratio`, `to_drawn_space`) now used by tab, toolbar, breadcrumb and chip input: hit the geometry that was painted, mapped through the window transform, falling back to a window-space layout when the zoom changed since the draw (`BC-10`). |

### Gate output

```
python -m unittest tests.test_scaling_probe_harness tests.test_scrollbar_scaling     tests.test_slider_scaling tests.test_control_hit_space_probe tests.test_button_visual_cache_scaling
Ran 18 tests ... OK

python -m unittest discover -s tests
Ran 4931 tests ... OK        (stage 1 closed at 4907)

python docs/intent/audit.py
ALL CHECKS PASSED

ruff delta: scrollbar 4→4, slider 9→3 (tracer removal), button 1→1,
toolbar 1→1, breadcrumb 1→1, chip input 5→5, tab 1→1, new modules 0
```

Real application, headless (`features/config.py` bootstrap, tiler fits the set):

```
app zoom: 0.3587
tab clicks correct: [True, True, True, True, True]
```

### Deviations

- The hit-space conversion moved into a shared helper instead of being repeated per
  control (the tab control's private copy was removed), because four controls now need
  the same rule.
- The probe harness re-arms the pygame display: another test module quits it earlier in
  a full-suite run, which surfaced as "cannot convert without format" during probes.
- `test_scrollbar_scaling` reads the thumb through `handle_rect(theme)` from inside the
  draw, so it measures the geometry the draw itself would paint.
