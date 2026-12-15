# Controls Demo — the one tab bar, page hosting, and what "matches the showcase" means

Reference for stage 1. The requirement is structural, not cosmetic: the demo window must
present the same tab bar as the showcase scene, and each tab owns the rest of the window.

## What the showcase does (the bar being matched)

`features/showcase/showcase_feature.py:183-204`:

```python
tab_strip_h = self.CATEGORY_TAB_STRIP_HEIGHT          # 34
tab_strip_gap = self.CATEGORY_TAB_STRIP_GAP           # 8
category_tabs = create_tab_control_from_specs(
    "control_showcase_category_tabs",
    Rect(root_content_rect.left, root_content_rect.top, root_content_rect.width, tab_strip_h),
    build_tab_builder_specs(self.SHOWCASE_CATEGORY_TABS, builder_prefix="", builder_suffix=""),
    selected_key=self._active_category_key,
    on_change=lambda key: set_active_category_helper(self, host, key),
)
content_rect = Rect(
    root_content_rect.left,
    root_content_rect.top + tab_strip_h + tab_strip_gap,
    root_content_rect.width,
    max(1, root_content_rect.height - tab_strip_h - tab_strip_gap),
)
```

Tab keys/labels (`SHOWCASE_CATEGORY_TABS`): `input`/Input, `display`/Display,
`chrome`/Chrome, `composite`/Composite, `data_bound`/Data-Bound.

The showcase uses the `TabControl` as a **strip selector**: `TabItem`s carry no content; the
per-category controls are separate scene controls whose `visible`/`enabled` flags are toggled by
`apply_category_visibility` (`gui_do/features/feature_lifecycle.py:257`). That is deliberate —
`TabControl.handle_event` does not dispatch events to `TabItem.content`, so content mounted as
tab content would draw but never receive input.

## Decision for the demo window (D-2)

Same shape, different host: the Controls Demo is a `WindowControl`, so the strip and the pages
are window children laid out on the window's *natural* content rect; the window's own render zoom
scales the whole subtree at draw time. Pages are `PanelControl`s that are siblings of the strip,
and exactly one is `visible` at a time — a page flag, not a layout re-solve.

Layout (design pixels, computed once in the presenter from `window.content_rect()`):

```
content_rect             = window.content_rect()
tab_strip_rect           = (content.left, content.top, content.width, TAB_STRIP_HEIGHT=34)
page_rect                = (content.left, content.top + 34 + TAB_GAP=8,
                            content.width, content.height - 34 - 8)
```

Each page is a `PanelControl` at `page_rect` (identical rect for every page, non-overlapping in
draw order because a hidden page is not drawn), plus a `LabelControl` caption, so a page is
identifiable before it holds controls.

`on_change(key)`:

1. ignore unknown keys and re-selection of the active key (matches `set_active_category`);
2. set `self._active_page_key`;
3. `page.visible = page.enabled = (page_key == active_key)` for every page;
4. if the focused control was on the page just hidden, move focus to the tab strip
   (the showcase's fallback logic, `showcase_runtime_helpers.apply_active_category_visibility`).

## File shape (demo layout standard)

```
features/controls_demo/
  __init__.py                     # export surface (unchanged)
  controls_demo_feature.py        # window ownership (unchanged)
  controls_demo_presenter.py      # builds strip + pages, owns active-page switching
  controls_demo_specs.py          # window spec + tab/page layout constants + tab table
  controls_demo_pages.py          # page builders: key -> (caption, builder); stages 3-7 fill this
```

Stage 1 ships `controls_demo_pages.py` with one builder per tab that creates the page panel and a
placeholder label; later stages replace a placeholder with that tab's controls without touching
the presenter.

## Requirements

- **S-11**: the Controls Demo window SHALL present a tab strip whose keys, labels and order equal
  the showcase's category tabs, and whose strip height and gap equal the showcase's metrics.
- **S-12**: every tab SHALL have a page occupying the whole content area below the strip
  (`content.height - strip_height - strip_gap`), and no page SHALL overlap another.
- **S-13**: exactly one page SHALL be visible at a time; switching tabs SHALL hide the previous
  page's controls (and disable input on them) in the same call.
- **S-14**: focus SHALL NOT remain on a control whose page was hidden.
- **S-15**: the strip SHALL be laid out in design pixels and SHALL scale with the window: at draw
  zoom `z`, its height resolution SHALL be `round(design_height * z)` (via the scaled factory),
  not the design height.
- **S-16**: page contents SHALL be built in design space; no page builder SHALL read the live
  window zoom.

## Gate

```
PYTHONPATH=. /usr/bin/python3 -m unittest tests.test_controls_demo_window
PYTHONPATH=. /usr/bin/python3 -m unittest discover -s tests
```

Acceptance: new tests pin S-11..S-16; suite stays at 4851 + new tests, all green; no new ruff
findings in `features/controls_demo/`, `gui_do/controls/data/tab_control.py`.

## Risks

| Risk | Mitigation |
| --- | --- |
| `TabControl` strip height is a class constant (`_TAB_H`) → S-15 fails at zoom | resolve through the factory in `_tab_strip_h`/`_build_tab_rects`, clamp to the control's own rect height |
| Pages receive no events because they are hidden siblings | assert dispatch on the visible page only; hidden pages are `visible = False` so scene/window dispatch skips them |
| Tab labels wrap into rows at small widths, changing `_tab_rows` and the drawn strip height | keep the strip rect at one design row; page rect is computed from the design strip height + gap, not from `_tab_strip_h()` after a draw |
| Presenter builds before the window has a content size | build from `window.content_rect()` inside `on_create`, after `super().on_create()` sets `visible = False`; guard zero/negative sizes with `max(1, …)` |

## Stage log (closed)

### Landed

| Area | Change |
| --- | --- |
| scaling core accessor | new `gui_do/theme/design_metrics.py` — `resolve_design_size(theme, pixels, *, minimum=1)`: the one place a control resolves a design-pixel constant; falls back to the design value when the theme has no factory (plain test themes, unscaled hosts) |
| tab strip scaling (PD-3) | `tab_control.py`: `_TAB_H` / `_TAB_PAD_H` resolve through `resolve_design_size`; new `_resolved_metrics(theme)`; `_tab_row_height_px` records the drawn row height so hit-testing and `_content_rect` stay in the last draw's rect space; `_tab_strip_h()` clamps to the control's own rect; `_build_tab_rects` stops at the last row that fits |
| demo specs | `controls_demo_specs.py`: `CONTROLS_DEMO_TABS` (showcase-identical keys/labels), `CONTROLS_DEMO_DEFAULT_TAB`, strip height 34 / gap 8, page padding/caption metrics, and `controls_demo_layout(content_rect) -> (strip_rect, page_rect)` |
| demo pages | new `controls_demo_pages.py`: `ControlsDemoPage` base (caption + placeholder note, `layout(rect)` entry point) and one subclass per tab, ordered by the tab table via `controls_demo_page_classes()` |
| demo presenter | `controls_demo_presenter.py`: builds the bar + five pages once at design size, exactly one page shown, `on_change` swaps visibility, resize reflows strip + pages + page children, focus leaves a hidden page via `shown_in_tree` (ancestor-aware visibility) |
| tests | new `tests/test_controls_demo_tab_shell.py` (18 tests, S-11..S-14/S-16) and `tests/test_tab_strip_scaling.py` (11 tests, `resolve_design_size` + S-15) |

### Gate output

```
python -m unittest tests.test_tab_strip_scaling tests.test_controls_demo_tab_shell tests.test_controls_demo_window
Ran 31 tests ... OK

python -m unittest discover -s tests
Ran 4880 tests ... OK          (baseline 4851, +29 new)

python docs/intent/audit.py
ALL CHECKS PASSED

ruff (touched files): delta 0 — tab_control.py 2 findings before and after
(UP035 typing.List, BLE001 the pre-existing text_size fallback)
```

### Real-application probe (headless, `features/config.py` bootstrap)

```
scene: main
controls demo window: WindowControl rect (0, 0, 1536, 888)
content rect: (0, 24, 1536, 864)
tabs: controls_demo_tabs items: ['input', 'display', 'chrome', 'composite', 'data_bound']
tabs rect: (0, 24, 1536, 34)
  page input: rect=(0, 66, 1536, 822) visible=True children=2
  page display/chrome/composite/data_bound: rect=(0, 66, 1536, 822) visible=False
visible pages: ['input']
zoom 0.5: canvas (768, 444), tab row drawn 16 (=32*0.5), tab rects inside, control rect restored to (0,24,1536,34)
painted bar samples: 3544          (the bar is actually drawn, not blank)
click on Display tab (108, 40) handled: True active: display visible: ['display']
zoom 1.0: strip height 32, row 32
```

### Deviations from the subplan

- The page builder is a **page class with a `layout(rect)` pass**, not a plain
  `build(rect) -> panel` function: a resize must reflow page children (caption widths),
  and rebuilding controls on every resize would drop their state — which stages 3-7
  depend on.
- Focus fallback reads **effective** visibility (`shown_in_tree`, ancestor chain) instead
  of a single node's `visible` flag, because a hidden page leaves its children's own flags
  alone. Kept in the demo module; promote it to `UiNode` if a third caller needs it.
- PD-3 (tab strip) landed here rather than in stage 2: the bar frames every later result,
  so stage 2 verifies it instead of fixing it.

## Post-close fix: the zoomed bar was unclickable (BC-5, PD-6)

Reported after the stage closed: at a scaled window the bar's tabs did not respond and no
page changed.

**Diagnosis.** A render-zoomed draw (`WindowControl._render_zoomed_canvas`) re-places the
whole subtree, draws, then restores every rect. `TabControl` cached `_tab_rects` *during*
that draw, so after the restore the cache described **canvas space** (`(0, 9, 17, 11)` at
`zoom 0.36`), while the window hands its children event positions mapped into **window
space** (`(796, 83)`). No tab rect could ever contain the event point, so the press was
consumed by the tab bar and no tab was selected. `_tab_row_height_px` was stale for the
same reason, which also shortened the strip's own hit band.

**Fix (`gui_do/controls/data/tab_control.py`).**
`_tab_layout(theme=None)` derives the layout on demand for the space at hand: `theme=None`
lays out in window space (the space events arrive in), a theme resolves metrics through its
factory for the draw it belongs to via `resolve_design_size`. `draw` uses the theme'd
layout and keeps `_tab_rects` draw-only; `handle_event` re-derives its own rects and
`_tab_strip_h()` is window-space by definition. `_content_rect()` takes the drawn strip
height from `draw` instead of re-deriving it.

**Proof (real app, headless, `features/config.py` bootstrap, zoom 0.3587):**

```
before: selected=input active=input
click at (748, 58) handled: True      # consumed by the bar, nothing selected
after : selected=display active=display
visible pages: ['display']
tab bar pixels changed: True
design tabs rect: (721, 68, 1536, 34)  row_h drawn: 11  strip_h(window): 32
```

**Regression tests** (`tests/test_tab_strip_scaling.py::TestTabHitTestingSpace`): a click at
the window-space tab rect selects after a scaled draw; a click at the *canvas-space* point
does not; a click below the strip is not consumed; a click with no theme still hits the
first tab.

**Class finding (PD-7).** `ToolbarControl._hit_rects`, `BreadcrumbControl._hit_rects` and
`ChipInputControl._chip_close_rects` have the same defect — interactive sub-rects built in
`draw` and compared against event points. They are unreachable inside a zoomed window until
their stage fixes them with the same `*_layout(theme=None)` pattern; stage 2 adds the
hit-space probe that pins the class.


