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

## Stage log

_(filled when the stage closes)_
