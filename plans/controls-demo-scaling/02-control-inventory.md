# Control inventory — what each control needs, and the evidence for it

40 control classes are exported from `gui_do`; 35 of them already appear in the showcase
(see `features/showcase/*_helpers.py`). Every one gets an entry in exactly one demo tab.

Columns below come from a static scan of `gui_do/controls/**` (`theme.fonts`, `render_text`,
`resolve_size`, `font_instance`, `blit(`, design-literal `max(1x)`/`min(1x)`, drag-anchor state,
tracer calls, `smoothscale`). **`resolve_size` is 0 in every control** — no control resolves a
design constant through the factory today. That is the systemic gap this programme closes.

## Tab map

### Input tab (`input`) — stage 3

| Control | Module | Lines | Risk channels |
| --- | --- | --- | --- |
| Button | `input/button_control.py` | 92 | checked in stage 2 (visual cache per ratio) |
| Toggle | `input/toggle_control.py` | 125 | text via factory; 1 blit |
| ButtonGroup | `input/button_group_control.py` | 177 | container of buttons; check child layout |
| Slider | `input/slider_control.py` | 438 | **drag** (13 anchor refs) + tracer ×4; lock rect two-income space |
| RangeSlider | `input/range_slider_control.py` | 254 | two thumbs; check both drag paths |
| Scrollbar | `input/scrollbar_control.py` | 401 | **PD-1/PD-2**, tracer ×4, `_drag_handle_axis_pixel` ×17 |
| Spinner | `input/spinner_control.py` | 291 | 5 font reads |
| TextInput | `input/text_input_control.py` | 612 | caret metrics, selection |
| TextArea | `input/text_area_control.py` | 725 | 9 font reads, wrap width, caret |
| Dropdown | `input/dropdown_control.py` | 278 | popup rect, item height |
| ChipInput | `input/chip_input_control.py` | 304 | 3 `render_text`, chip flow metrics |
| SplitButton | `input/split_button_control.py` | 321 | two hit zones, 1 design literal |
| ImageButton | `input/image_button_control.py` | 147 | **asset** channel — already scales the asset to the rect |
| ColorPicker | `input/color_picker_control.py` | 378 | `smoothscale` ×3, popup geometry |
| DatePicker | `input/date_picker_control.py` | 434 | 10 design literals, calendar cell metrics |
| TimePicker | `input/time_picker_control.py` | 335 | 4 `render_text`, 2 literals |

### Display tab (`display`) — stage 4 (done)

| Control | Module | Lines | Pre-stage evidence |
| --- | --- | --- | --- |
| Label | `display/label_control.py` | 124 | 2 font reads, 1 `render_text` — text only |
| RichLabel | `display/rich_label_control.py` | 390 | 12 font reads + 2 `render_text`, 2 blits |
| Image | `display/image_control.py` | 82 | asset channel (`smoothscale` present) |
| AnimatedImage | `display/animated_image_control.py` | 112 | asset + frame animation |
| ProgressBar | `display/progress_bar_control.py` | 213 | no font/blit — pure geometry; check design literals |
| Breadcrumb | `display/breadcrumb_control.py` | 209 | 1 font read, 2 `render_text`, chevron geometry |
| ArrowBox | `display/arrow_box_control.py` | 97 | arrow polygon points — check whether they derive from the rect |
| Frame | `display/frame_control.py` | 50 | frame bitmap drawn at the rect |

### Chrome tab (`chrome`) — stage 5 (done)

The chrome-tier controls are written against a *scene* root (`host.control_showcase_root`,
`SceneTaskPanelBuilder`, `app.scene`). Embedding them in a window degrades some behaviours; each
gets an explicit disposition in its stage.

| Control | Module | Lines | Note |
| --- | --- | --- | --- |
| MenuStrip | `chrome/menu_bar_control.py` | 946 | 10 font reads; `add_menu_strip_from_spec` expects a scene root |
| Toolbar | `chrome/toolbar_control.py` | 243 | 1 font |
| StatusBar | `chrome/status_bar_control.py` | 158 | 1 font |
| NotificationPanel | `chrome/notification_panel_control.py` | 364 | 13 font reads, thumb drag ×3 |
| TaskPanel | `chrome/task_panel_control.py` | 341 | no font/blit: geometry only |
| WindowToggleButton | `input/window_toggle_button_control.py` | 130 | own font role |

### Composite tab (`composite`) — stage 6 (done)

| Control | Module | Lines | Risk channels |
| --- | --- | --- | --- |
| Panel | `composite/panel_control.py` | 1385 | container: `_window_hit_rect`, display-rect maths already present |
| ScrollView | `composite/scroll_view_control.py` | 409 | thumb drag ×5, 2 design literals |
| Splitter | `composite/splitter_control.py` | 282 | divider thickness (design px) |
| Expander | `composite/expander_control.py` | 265 | header height, 1 `render_text` |
| OverlayPanel | `composite/overlay_panel_control.py` | 47 | trivial wrapper |
| DockWorkspacePanel | `composite/dock_workspace_panel.py` | 220 | 4 font reads |
| ErrorBoundary | `composite/error_boundary.py` | 269 | 2 font reads |

### Data-bound tab (`data_bound`) — stage 7 (done)

| Control | Module | Lines | Risk channels |
| --- | --- | --- | --- |
| DataGrid | `data/data_grid_control.py` | 590 | virtualized, thumb drag ×2, row heights |
| ListView | `data/list_view_control.py` | 606 | virtualized, thumb drag ×2 |
| Tree | `data/tree_control.py` | 522 | virtualized, thumb drag ×2, row heights |
| TabControl | `data/tab_control.py` | 333 | **PD-3**: `_TAB_H`/`_TAB_PAD_H`/`_FONT_SCALE` |
| Canvas | `canvas/canvas_control.py` | 245 | **S-10**: logical buffer vs draw rect, presentation cache (already implemented — verify) |

## Known defects carried into the stages

| Id | Where | Defect |
| --- | --- | --- |
| PD-1 (**fixed, stage 2**) | `scrollbar_control.handle_rect` | press-time `_drag_handle_axis_pixel` used as draw geometry → thumb drawn at a natural-space pixel inside a scaled rect while dragging |
| PD-2 | `scrollbar_control._handle_length` (**fixed, stage 2**) | thumb floor `12` design px (and `12` when `content_size <= 0`) not resolved for the ratio |
| PD-3 | `tab_control` | `_TAB_H = 32`, `_TAB_PAD_H = 12` read in `draw`, never resolved → strip kept design height inside a scaled window. **Fixed in stage 1**; stage 2 verifies at 0.25/0.35 |
| PD-4 | `slider_control` | same press-time-anchor draw pattern as PD-1 to be confirmed by probe |
| PD-5 | `scrollbar_control`, `slider_control` | `pexlog` tracer calls + `_debug_zoom_probe` reference (debug scaffolding) |

Each PD gets a red test before its fix; fixes are listed as `BC-n` in `00-decisions.md`.
