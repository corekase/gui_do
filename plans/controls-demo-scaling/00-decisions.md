# Decision log

Two classes. `D-n` = choices taken during this programme. `BC-n` = observable behaviour changes
that land in shipped code. ### marks a question that genuinely needs the user; each carries a
recommendation so the answer is one word.

## Questions for the user

| # | Question | Recommendation |
| --- | --- | --- |
| ###Q-1 | Should the demo's five tabs mirror the showcase categories (`input`/`display`/`chrome`/`composite`/`data_bound`), or should each control get its own tab (~40 tabs, wrapping into rows)? | **DECIDED: mirror the categories.** The user approved this. The bar matches the showcase bar, and 40 tabs would consume several rows of vertical space in a zoomed window. |
| ###Q-2 | Chrome-tier controls (MenuStrip, TaskPanel, StatusBar, NotificationPanel) expect a *scene* root, not a window. Host them inside the Controls Demo window anyway (degraded), or leave them in the showcase and mark them not-embeddable? | **Try the window host first, degrade per control, and record what cannot be embedded.** A control that only works in a scene root is a finding worth having; a silent omission is not. |

## Refactor / integration choices

| # | Decision | Rationale |
| --- | --- | --- |
| D-1 | Pages are sibling `PanelControl`s with a `visible` flag, not `TabItem.content` | `TabControl.handle_event` never dispatches to content; content-mounted pages would draw but be dead to input. Same shape as the showcase. |
| D-2 | Tab strip metrics come from the demonstrate constants in `controls_demo_specs.py`, pinned equal to the showcase's by a test | Demo features must not import each other's layout constants at runtime (they are separate packages), but drift is what "matches" forbids — so the equality is asserted in a test rather than shared through an import. |
| D-3 | Scaling stays in the two existing authorities (`ViewTransform` for space, the graphics factory for pixel metrics) | The user's standing requirement: one core, used by every control. No new abstraction layer; stage 2 audits the existing one and closes the gap where controls bypass it. |
| D-4 | Design-pixel constants are allowed in presenter/build code only; anything used inside `draw(...)` resolves through `theme.graphics_factory.resolve_size(...)` | The factory is per-ratio and already handed to `draw` as the scaled theme; a literal in the draw path is the defect that survives zoom. |
| D-5 | `pexlog` / `_debug_zoom_probe` tracer calls in `scrollbar_control.py` and `slider_control.py` are removed when the drag path is proven by probe (stage 2) | They are debug scaffolding, not behaviour; keeping them means grepping a log to learn what a test should assert. |
| D-6 | `features/showcase/showcase_runtime_helpers.py` has three functions defined twice (lines 26–146 and 151–273, identical bodies: `col_width`, `default_rect`, `set_active_category`, `apply_active_category_visibility`, `build_scene_task_panel`, `on_update` are declared twice; the later block wins) | Not part of this programme's goal; needs an evidence-first `cruft` pass. Recorded here so it is not silently "fixed" mid-stage, and so a reviewer knows the duplicate is known. |
| D-7 | Demo page builders live in `controls_demo_pages.py`, one function per tab, added/replaced per stage | Keeps the presenter stable across six stages and keeps each stage's diff inside one file. |
| D-8 | Controls that lay out interactive sub-items measure text through one shared helper (`theme.design_metrics.measure_text_width`) | Hit geometry and drawn geometry must come from the same numbers; a per-control estimate would drift and a blind `except` per call site adds lint debt. Toolbar, breadcrumb, chip input and tab control all use it. |

## Declared behaviour changes

Each row needs a test that fails before the change and passes after it.

| # | Change | Why it is safe | Where it shows |
| --- | --- | --- | --- |
| BC-1 | `ScrollbarControl.handle_rect()` derives the thumb position from `offset` in the *current* rect space while dragging, instead of returning the press-time `_drag_handle_axis_pixel` as draw geometry | `_drag_handle_axis_pixel` remains the drag-math input; only the drawn thumb stops using a stale pixel. The value already tracks the pointer for a continuous drag, so the drawn thumb and the model agree by construction. | a zoomed window: the thumb no longer paints outside its track mid-drag |
| BC-2 | `ScrollbarControl._handle_length()` floors the thumb at `resolve_size(12)` (scaled) instead of `12` design px, and returns the resolved floor when `content_size <= 0` | The floor exists so the thumb stays grabbable; scaling it keeps it grabbable *and* proportional inside a zoomed window. At zoom 1.0 nothing changes. | deep zoom (`z ≤ 0.2`): thumb no longer occupies half the track |
| BC-3 | `TabControl` strip height and tab padding resolve through the factory, clamped to the control's own rect height | The strip currently keeps its design height while its rect shrinks, so labels are drawn outside the bar. Clamping is strictly safer than overflowing. | a zoomed window hosting a TabControl |
| BC-4 | Button visual cache keyed per draw ratio (in addition to size/text/role/font revision) | Same pixels; stops a zoomed window from re-rasterising every button on every frame it redraws | zoomed window frame cost |
| BC-7 | `TabControl` hit-tests against the layout the last draw produced, converting the window-space event point into that draw's canvas space through `ViewTransform` (falling back to a window-space layout when the zoom changed since the draw) | A click must land on the tab that is painted. Deriving hit geometry independently from the drawn geometry made the two disagree by a growing amount in x (drawn bar 102 px wide vs a design layout of 370 at zoom 0.36, perfectly aligned at the left end and off by a tab at the right). At zoom 1.0 nothing changes. | any zoomed window hosting a tab bar |
| BC-8 | `_ScaledFonts` applies the render ratio exactly once (a caller-supplied size is already resolved) and applies its 8 px design floor *before* the ratio | The facade scaled both `scaled_size()` output and any explicit size, so at zoom 0.5 controls asked for 8 px and got 4 px; floored after the ratio, labels stayed 8 px while the bar halved. Both made x geometry non-proportional. At zoom 1.0 no change. | text size/width in every zoomed window |
| BC-9 | `ColorTheme.scaled(ratio)` / `fonts_for(ratio)` cache under the rounded key but hand the *requested* ratio to the view | The view reported the rounded key back as its ratio, so the drawn-layout ratio never compared equal to the live zoom (0.3587 vs 0.3586685) and hit-testing silently fell back to a different layout. | zoomed hit-testing |
| BC-6 | Toolbar, breadcrumb and chip-input derive their item geometry on demand per coordinate space (`_item_layout` / `_segment_layout` / `_chip_layout` / `_close_layout`, `theme=None` = window space) instead of reusing rects cached during `draw` | Same defect class as BC-5. Draw and hit-testing now share one layout function, so they cannot disagree; at zoom 1.0 the geometry is unchanged (within 1 px per item, because positions now come from measured text instead of the rendered shadow surface). | a zoomed window: toolbar buttons, breadcrumb segments and chip close buttons are clickable |
| BC-5 | `TabControl` re-derives its tab layout on demand per coordinate space (`_tab_layout(theme)`) instead of caching draw-time rects for hit-testing; `_tab_rects` is draw-only and `_tab_strip_h()` always reports window space | A render-zoomed draw re-places this control's rect, so rects produced during the draw are canvas-space while events arrive in window space; comparing the two made every tab in a zoomed window unclickable (press consumed, no tab change). At zoom 1.0 the layout is identical to before. | the demo tab bar at `zoom < 1`: a click now selects the tab and shows its page |
