# Controls Demo: per-control integration + window-scale correctness

Master plan. Step 1 is approved to start; later stages are sequenced but their
per-control findings are discovered by probes, not assumed here.

## 1. Goal

1. The desktop demo's **Controls Demo window** becomes the interactive test bed: it
   carries the same top tab bar as the showcase scene, one tab per control category,
   and every exported control is hosted inside it exactly once.
2. Every control hosted there is **correct under window render zoom** (the desktop
   demo tiles windows, so the Controls Demo window is drawn at `zoom < 1` whenever
   peers are open).
3. All scaling goes through **one core** — no control computes a scale factor or
   converts a coordinate by hand.
4. Controls are corrected for **general use** where the integration exposes a defect
   (not only zoom defects).

## 2. Baseline (recorded before any change)

| Gate | Baseline | Command |
| --- | --- | --- |
| Unit suite | **4851 tests, OK**, ~1.2 s (4994 after stage 7) | `PYTHONPATH=. /usr/bin/python3 -m unittest discover -s tests` |
| Intent audit | **ALL CHECKS PASSED** (22 docs, 629 claims) | `/usr/bin/python3 docs/intent/audit.py` |
| Ruff, repo-wide | **RED — 1072 findings** (pre-existing) | `ruff check .` |
| Ruff, files in scope | **18 findings** — `features/controls_demo/controls_demo_feature.py:20 RUF012`; `gui_do/app/view_transform.py` 8× RUF046; `gui_do/controls/base/_thumb_drag_lock.py` UP035 + S110 + BLE001; `gui_do/controls/input/button_control.py:58 SIM102`; `gui_do/controls/input/scrollbar_control.py` 4× RUF046 | `ruff check --output-format=concise features/controls_demo/ gui_do/controls/input/scrollbar_control.py gui_do/controls/input/button_control.py gui_do/app/view_transform.py gui_do/controls/base/_thumb_drag_lock.py` |

**Interpreter:** the `python` on `PATH` is the agent venv and has no pygame. Use
`/usr/bin/python3` (pygame-ce 2.5.8) with `PYTHONPATH=/home/corekase/Dropbox/Code/gui_do`,
`SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy`.

Lint is stated as a **delta**: touched files may not gain findings, and new code must be
clean. "Ruff passes" is not a usable signal in this repo.

## 3. Ground rules

- Framework never imports the demo (`gui_do/` ↛ `features/`); demo imports the framework
  root only (`from gui_do import ...`).
- Demo layout standard stays: one folder per feature, `*_feature.py` + `*_specs.py`,
  bootstrap wiring only in `features/config.py`.
- No version bump, no release tag, no regeneration of `README.md`/`TUTORIAL.md`/`MANUAL.md`
  unless asked.
- `gui_do/controls/**` public surface frozen: no renames, no signature changes to public
  methods; behaviour changes get a `BC-n` row in `00-decisions.md`.
- Design (natural) pixel constants are allowed **only** in presenter/definition code that
  runs before the draw. Anything consumed inside `draw(...)` resolves through
  `theme.graphics_factory.resolve_size(...)`.
- One probe per control, not one probe per symptom: the harness in stage 2 is reused by
  every later stage.

## 4. The scaling core (what already exists — stage 2 audits it)

| Concern | Single authority | Entry point used by controls |
| --- | --- | --- |
| space conversion (window↔screen) | `gui_do/app/view_transform.py` — `ViewTransform`, `transform_for(node)`, `IDENTITY` | `app.pointer_position_for(control)`, `app.set_pointer_from_control(control, pos)`, `app.screen_rect_for_control/id` |
| pixel-metric resolution | `BuiltInGraphicsFactory` (`scale`, `resolve_size(px)`, `fonts`) reached via `ColorTheme.factory_for(ratio)` | `theme.graphics_factory.resolve_size(px)` inside `draw/build_*` |
| the scaled theme handed to controls | `ColorTheme.scaled(ratio)` → `ScaledThemeView`; `fonts_for(ratio)` → `_ScaledFonts` | the window passes `theme.scaled(zoom)` to `_draw_at_native` during a zoomed draw, so `theme.*` is already the scaled view inside `draw` |
| the zoomed draw itself | `WindowControl._render_zoomed_canvas` (`zoom`, `display_rect`, `_scale_rects`/`_restore_rects`, `_render_zoom_active`) | not used by controls |

Verified facts (stage 2 confirms, with probes):

- **Button**: correct by construction — rebuilds visuals on `(style, text, font_role, width,
  height, font_revision)` and gets size+font from the (already scaled) factory. Residual:
  the cache key alternates natural↔scaled while a zoomed window redraws, so a zoomed window
  re-rasterises every button every frame. Fix by keying the cache per ratio *or* by keeping a
  small per-ratio LRU. (Perf, not visuals.)
- **Horizontal scrollbar**: geometry is rect-relative and its thumb length/travel scale
  proportionally (measured: thumb/track = 0.2417 at zoom 1.0, 0.2417 at 0.5, 0.2333 at 0.25).
  Two defects found by reading the code, both to be proven by probe in stage 2:
  1. `handle_rect()` returns `_drag_handle_axis_pixel` **as draw geometry** while dragging. That
     value is window-space (press-time), but during a zoomed draw `self.rect` is scaled, so the
     thumb is painted at a natural-space pixel inside a scaled track (and can leave the track).
     → `PD-1`.
  2. `_handle_length()` floors the thumb at `max(12, base)` design pixels (and returns `12`
     when `content_size <= 0`), so at deep zoom the thumb is disproportionately long
     (12/60 at zoom 0.25 → the floor wins below ~0.2) → `PD-2`.
- **TabControl** (needed by stage 1): `_TAB_H = 32`, `_TAB_PAD_H = 12`, `_FONT_SCALE = 1.0`
  are design constants read inside `draw`; the strip keeps full height while the window
  scales → `PD-3`. The tab strip must scale in stage 1, because it frames every other result.

## 5. Stage map

| # | Stage | Artifact | Deliverable | Gate |
| --- | --- | --- | --- | --- |
| 0 | Baseline + plan | this file set | recorded gates | suite + audit green |
| 1 | Controls Demo tab shell | `03-subplan-01-demo-tab-shell.md` | top tab bar matching the showcase, one page per tab, only the active page visible | demo-window tests + suite |
| 2 | Scaling core audit + probe harness | `04-subplan-02-scaling-core.md` | `tests/scaling_probe.py`; button/scrollbar/tab-strip confirmed; `PD-1..3` fixed | probe teardown (ratios within 1 px) + suite |
| 3 | Input tab | `05-subplan-03-input-tab.md` | Button, Toggle, ButtonGroup, Slider, RangeSlider, Scrollbar, Spinner, TextInput, TextArea, Dropdown, ChipInput, SplitButton, ImageButton, ColorPicker, DatePicker, TimePicker | per-control probe + suite |
| 4 | Display tab | `06-subplan-04-display-tab.md` | Label, RichLabel, Image, AnimatedImage, ProgressBar, Breadcrumb, ArrowBox, Frame | per-control probe + suite |
| 5 | Chrome tab | `07-subplan-05-chrome-tab.md` | MenuStrip, Toolbar, StatusBar, NotificationPanel, TaskPanel, WindowToggleButton (controls that require a scene root get an explicit, documented host, or are hosted in the showcase and listed as not-embeddable) | probe + suite |
| 6 | Composite tab | `08-subplan-06-composite-tab.md` | Panel, ScrollView, Splitter, Expander, OverlayPanel, DockWorkspacePanel, ErrorBoundary | probe + suite |
| 7 | Data-bound tab | `09-subplan-07-data-tab.md` | DataGrid, ListView, Tree, TabControl, Canvas | probe + suite |
| 8 | Close out | `10-verification.md` | real-app headless interaction probe at `zoom < 1`; tracer cruft removed; intent claims updated; lint delta zero | full gate set |

Each stage ends green. A stage that cannot finish lands its mechanism inert and reports the
migration list.

### Rule applied to every control (the per-control checklist)

For a control hosted in a page, all six channels are checked, in this order:

1. **geometry** — draw-path constants (`max(12, …)`, paddings, floors, `_TAB_H`-style class
   constants) → `resolve_size`.
2. **text** — held font handles must come from `theme.fonts` (the scaled facade) or
   `theme.render_text`; no post-render `smoothscale` of glyphs.
3. **assets** — caller bitmaps/icons presented at the drawn rect, cached per
   `(bitmap identity, target size)`.
4. **input** — prefers `event.pos`, falls back to `app.pointer_position_for(self)`; the lock
   rect keeps an owner-space copy for control maths and publishes the mapped copy to capture.
5. **repaint** — a control compositing into its own surface must invalidate on buffer redraw.
6. **gesture state** — no press-time pixel used directly as draw geometry.

Then a **general-use** pass (interaction sanity at zoom 1: hover/press/focus/keyboard/
callback), and finally the probe at `zoom ∈ {1.0, 0.75, 0.5, 0.35}`.

## 6. Status

- [x] Stage 0 — baseline recorded
- [x] Stage 1 — tab shell (see `03-subplan-01-demo-tab-shell.md` § Stage log)
- [x] Stage 2 — core audit + probe (`04-subplan-02-scaling-core.md` § Stage log)
- [x] Stage 3 — input tab (`05-subplan-03-input-tab.md` § Stage log)
- [x] Stage 4 — display tab (`06-subplan-04-display-tab.md` § Stage log)
- [x] Stage 5 — chrome tab (`07-subplan-05-chrome-tab.md` § Stage log)
- [x] Stage 6 — composite tab (`08-subplan-06-composite-tab.md` § Stage log)
- [x] Stage 7 — data-bound tab (`09-subplan-07-data-tab.md` § Stage log)
- [ ] Stage 8 — close out
