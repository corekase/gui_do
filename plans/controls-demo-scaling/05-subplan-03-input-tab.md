# Stage 3 — Input tab

Adds the 17 input-tier controls to the `input` page of the Controls Demo window and makes each
correct under render zoom and in general use.

## Page layout (design space)

One `PanelControl` page, caption label at the top, then a small grid: two columns of labelled
slots. Slot height comes from a local `make_labeled_slot_height_fn` equivalent (caption 18 +
gap 4 + control height). Existing showcase construction code is the reference for each control's
arguments — the demo re-uses the same constructors with different ids and wiring, not by importing
the showcase.

Live wiring (what makes the page a test bed rather than a gallery):

| Control | Live behaviour |
| --- | --- |
| Slider / RangeSlider | drive a value label |
| Scrollbar | scroll a `ScrollView` page or a label strip |
| Toggle / ButtonGroup | report state to a label |
| TextInput / TextArea | echo text to a label |
| Dropdown / DatePicker / TimePicker / ColorPicker / ChipInput | echo value to a label |
| Button / SplitButton / ImageButton | count clicks in a label |
| Spinner | step a value label |
| WindowToggleButton | toggles a sibling window (real window toggle) |

## Per-control order and gates

Order: Button (already covered) → Toggle → ButtonGroup → Slider (PD-4) → RangeSlider → Scrollbar
(PD-1/2 proven) → Spinner → TextInput → TextArea → Dropdown → ChipInput → SplitButton →
ImageButton → ColorPicker → DatePicker → TimePicker → WindowToggleButton.

For each control:

1. add it to `controls_demo_pages.build_input_page` with a caption and live wiring;
2. run the six-channel checklist (`README.md` §5);
3. add a ratio probe row to `tests/test_control_scaling_input.py` (new module, uses
   `tests/scaling_probe.py`);
4. run `python -m unittest tests.test_control_scaling_input tests.test_controls_demo_window`.

## Acceptance

- All 17 controls render and interact at `zoom ∈ {1.0, 0.5, 0.35}`; no control rect escapes its page.
- Every drag control (Slider, RangeSlider, Scrollbar) latches and tracks at `zoom < 1` with the
  thumb/handle drawn inside its track.
- Every text-bearing control's glyph height ratio ≈ `zoom` (measured via `font_instance().line_height`).
- Suite green; lint delta zero on touched files.

## Risks

| Risk | Mitigation |
| --- | --- |
| Pickers open popups/overlays that are scene-level, not page-level | host popup controls as window children (they already resolve `app.scene`), assert they open at zoom < 1 in the probe |
| Text inputs capture keyboard focus and steal the demo's shortcuts | tab-index the page controls explicitly; assert F5/F1 still work with the page focused |
| A control's fixed pixel sizing fights the page grid | sizes come from the page layout in design space; the control only reads `rect` |

## Stage log (closed)

### What landed

| Area | Result |
| --- | --- |
| page base | `ControlsDemoPage` moved to `controls_demo_page_base.py` (a filled page needs the base, the registry needs both — one module meant a cycle). New `layout(rect)`/`_layout(rect)` hook pair reported in the code as `_layout_rects`. |
| page | `controls_demo_pages.py` rewritten as the tab registry; tab list read from specs. |
| input page | `controls_demo_input_page.py` with all 17 input-tier controls wired live into a status label; 13 probe tests. |
| root exports | `ImageButtonControl`, `WindowToggleButtonControl`, `UiNode` added to the root API (demo may import root only). |
| thumb press | slider + scrollbar press against the *drawn* thumb (BC-12). |

### Gate output

```
python -m unittest tests.test_control_scaling_input            Ran 13 tests ... OK
python -m unittest discover -s tests                            Ran 4944 tests ... OK   (stage 2: 4931)
python docs/intent/audit.py                                     ALL CHECKS PASSED
ruff: new modules clean; slider 3->3, scrollbar 4->4, __init__ 1 (pre-existing RUF022)
```

Real app, headless, zoom 0.3587, 18 controls on the page (2230 painted samples): toggle
press reached the control (`Input status: toggle on`); a painted-button press reached it
(`pressed=True`).

### Open finding (PD-12), not scaling-related

Through `app.process_event` a **mouse-up never reaches a window-hosted control**: the press
arrives (button `pressed=True`), the release does not, so press/release buttons never
complete a click. Reproduced at zoom **1.0** and with real pygame events, so it is an
application-level routing gap rather than a render-zoom defect. Toggle (down-based), drags
and typing are unaffected, and the same control fires when dispatched through its own entry
point (what the probes do). Recorded in the inventory as PD-12 for a dedicated pass.

## Post-close fixes (reported from the running demo)

**Range slider: the cursor drew lower than the handle while dragging.** The control passed
its *design* rect to `pointer_capture.begin`, with no `screen_rect_for` mapper. The capture
clamps the screen pointer, so inside a zoomed window the cage was larger than the painted
band and extended below it — the virtual cursor was clamped there. Fixed by handing the
capture an owner-space cage plus a mapper (`app.screen_rect_for_control`, which turned out
to be **missing** from `GuiApplication` while `screen_rect_for_id` already called it; it is
implemented now). Real app at zoom 0.3587: drag target 70 px below the band → logical
pointer `(835, 182)` inside band `(725, 174, 269, 9)`.

**Dropdown: the list opened far below the button, and only its top pixels responded.**
`_show_overlay` anchored the scene-level overlay to the *design* rect and used unscaled row
heights, so at zoom 0.36 the panel opened hundreds of pixels lower and covered the button,
swallowing later presses. Now it anchors to `display_rect(self)` with `display_scale`-scaled
row height and width (same fix applied to the split-button menu). Real app: clicks at 15 %,
50 % and 90 % of the painted button all open it, popup gap below the button = 0.

Both are pinned by `tests/test_control_scaling_input.py::TestPopupAnchoringAtZoom` and
`TestRangeSliderCaptureCage`.

### Graphics follow-up (reported from the running demo)

Both controls worked; their *elements* were still drawn at design size:

- **Range slider** — handle radius (8), track height (4) and corner radius were raw design
  constants, so at zoom 0.36 the handles stayed full size on a shrunken bar. Resolved per
  draw now. A second, independent slip: `_value_to_x` took the track span from the resolved
  radius but offset the centre by the design radius, shifting every handle right — the right
  handle ran past the control and a strip of bar stayed visible at the left end. One radius
  now drives both span and inset; the handles sit flush with both edges at 1.0 / 0.5 / 0.35.
- **Dropdown** — text/arrow inset (6 px) and corner radius (3) resolved. Its popup is
  scaled like the window it belongs to: `OverlayManager.show(..., theme=...)` hands the
  overlay the window's scaled theme, and row height / panel width follow `display_scale`.
  Real app: popup 269×30 under a 269×11 button at zoom 0.3587 (previously full size).
- **Split button** — same popup treatment, plus its 14 px arrow-column floor resolved.

Pinned by `TestPopupAnchoringAtZoom` (anchor + design-sized popup) and the range-slider
draw/containment probes.

### Range-slider drag follow-up

- **The release is deferred by the panel, not lost.** `PanelControl` holds a control's
  release for the double-click interval and re-dispatches it via
  `window.dispatch_content_mouse_event`. That is correct for a click (a button fires a few
  frames later, confirmed in the app) and wrong for a drag: the control kept dragging with
  the cursor cage-clamped for the whole interval, then released with the physical pointer
  elsewhere — the reported jump. Presses that start a pointer capture now skip the
  deferral (`BC-18`).
- **Cage follows the axis.** The capture cage was the whole control rect, so the pointer
  could slide to the control's edge after the handle had stopped. It is now the handle
  travel: inset by the handle radius, one pixel tall on the cross axis (`BC-19`).
- **No jump on release.** The widget warps the hardware pointer to the drawn position when
  the drag ends, exactly as the slider and scrollbar do.

Real app at zoom 0.3587: press captures → pointer pinned inside the band on every move →
release ends capture immediately (`dragging 0`) with the logical pointer unchanged at the
track end.

**Overshoot debt.** Two rounds were needed. Clamping the *absolute* position removed the
value-side drift but not the perceived debt: the drawn cursor is clamped too, so the hand
still had to travel the overshoot back. The range slider now captures **relative** motion
like the slider and scrollbar — the capture keeps a virtual cursor advanced by the hand's
deltas, and the value follows it — which makes overshoot cost nothing. The cage spans one
extra pixel so a drag reaches exactly 100 / 0.

Real app at zoom 0.3587 — right end: `+120 → 100`, `+200 → 100`, `+300 → 100`, `-20 → 92`,
`-20 → 84`. Left end: `-100 → 0`, `-250 → 0`, `+20 → 7`, `+20 → 15`. Release ends the
capture immediately in both cases.

**Harness note.** `tests/scaling_probe.py` was clobbered by an editing slip during this
pass (it is untracked, so git could not restore it) and has been rewritten with the same
surface plus the additions this stage needed: the window's `view_zoom`/`view_origin` stamp
in `probe.event`, `screen_from_window_point`, `presses`/`releases`, and a pointer-capture
stub that records `use_relative_motion`/`screen_rect_for`. It is worth committing soon so
the next slip is recoverable.

### Button label centring

The box-style button built its bitmap with a hard-coded 1 px upward nudge
(`get_rect(center=(w // 2, h // 2 - 1))`). Measured across scales, the label ink sat
0.5–1.0 px above the bitmap centre at every ratio — invisible in the 32 px design button,
a third of the height in the 11 px scaled one, so scaled buttons looked vertically
off-centre while staying centred horizontally. The nudge is gone and the label is now
centred exactly (measured ink centre 0.0 px off at 0.75/0.5/0.35, +0.5 at 1.0 from the
shadow surface's extra pixel). Pinned by `TestButtonLabelCentring`.
