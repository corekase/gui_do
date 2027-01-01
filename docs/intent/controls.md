# Controls — System Intent

| | |
| --- | --- |
| Package | `gui_do/controls/` (sub-packages: `base`, `input`, `display`, `chrome`, `composite`, `data`) |
| Tier | 7 (controls) |
| Claim prefix | `CTL` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/public_api_spec.md` (root surface), `docs/unified_layout_spec.md` (focus order) |

## 1. Purpose

The controls system owns **interactive UI building blocks** and, most importantly, the
foundational `UiNode` contract that every control (and every scene root) implements. `UiNode`
defines the universal node protocol — geometry, tree traversal, focus, drag-and-drop, event
handling, draw phases, state capture/restore, and scoped theming — so that any control can be
composed into any container, laid out by any layout engine, and driven by the event pipeline
uniformly.

On top of `UiNode`, the sub-packages provide concrete control families: interactive inputs,
display widgets, window chrome, composite containers, and data-bound/virtualized controls.

## 2. Scope & Boundaries

**In scope:**

- `controls/base`: `UiNode` (foundational node contract), `AbstractTextInputControl`, and the
  shared control-base mixins (`_AxisDragControlBase`, `_FocusActivatableControlBase`,
  `_HoverPressControlBase`, `_TextButtonControlBase`, `_TextEditFocusBase`,
  `_VirtualizedScrollListBase`).
- `controls/input`: push buttons, toggles, sliders/spinners, text inputs, pickers, dropdowns.
- `controls/display`: labels, images, progress, breadcrumbs, animated images, frames.
- `controls/chrome`: `WindowControl`, `WindowPresenter`, `MenuStripControl`, `ToolbarControl`,
  `StatusBarControl`, `TaskPanelControl`, `PropertyInspectorPanel`, `NotificationPanelControl`.
- `controls/composite`: `PanelControl`, `ScrollViewControl`, `SplitterControl`, `ExpanderControl`,
  `DockWorkspacePanel`, `OverlayPanelControl`, `ErrorBoundary`.
- `controls/data`: `DataGridControl`, `ListViewControl`, `TabControl`, `TreeControl`, plus the
  virtualization machinery (`MeasurePolicy`, `VirtualizedWindow`, `RecyclePool`,
  `VirtualizationCore`).
- `controls/canvas`: `CanvasControl` (resolution-independent drawable surface with a logical
  (virtual-resolution) drawing space), `CanvasEventPacket`, `CanvasViewport`.

**Out of scope (owned elsewhere):**

- Event normalization/dispatch → `events/` (`EVT`).
- Focus tracking policy → `focus/` (`FOC`).
- Layout arrangement → `layout/` (`LAY`).
- Visual tokens/fonts → `theme/` (`THM`).
- Drawing primitives → `graphics/` (`GFX`).
- Data observables/binding → `data/` (`DATA`).

## 3. Core Abstractions

### 3.1 `UiNode` — the universal node contract

`UiNode` is the base node for all controls and scene roots. Its contract is the single most
important thing this subsystem pins down.

- **CTL-001**: `UiNode` SHALL expose `visible`, `enabled`, and `focused` as settable state, with
  convenience `show()`/`hide()`/`enable()`/`disable()`.
- **CTL-002**: `UiNode.accepts_focus()` SHALL report whether the node can take keyboard focus;
  `accepts_mouse_focus()` SHALL report whether it should focus from a mouse click (informational
  nodes like `LabelControl` return false).
- **CTL-003**: `UiNode` SHALL support a `control_id` used for focus targeting and state
  capture/restore, and `set_accessibility(role, label)` / `set_tab_index(index)` SHALL attach
  accessibility and tab-order metadata.
- **CTL-004**: `UiNode` SHALL support tree traversal: `ancestors()`, `find_descendant(control_id)`
  (BFS), `find_descendants(predicate)`, `find_descendants_of_type(type)`, `is_root()`, `depth()`,
  `sibling_index()`, `siblings()`, `root()`.
- **CTL-005**: `UiNode` SHALL support geometry mutation: `set_pos(x, y)`, `resize(w, h)`,
  `set_rect(rect)`, each invalidating for redraw; and coordinate conversion
  `local_to_screen(pos)` / `screen_to_local(pos)` accounting for `set_local_offset(dx, dy)`.
- **CTL-006**: `UiNode` SHALL support parenting: `add_child(child)`, `remove_child(child, dispose)`,
  `clear_children(dispose)`, with `on_mount(parent)` / `on_unmount(parent)` lifecycle hooks and
  `dispose()` / `disposed()`.
- **CTL-007**: `UiNode` SHALL support invalidation: `invalidate()`, `clear_dirty()`, `dirty`, and
  `set_invalidation_tracker(tracker)` to attach an `InvalidationTracker` (from `data/`).
- **CTL-008**: `UiNode` SHALL expose role predicates `is_window()`, `is_task_panel()`,
  `is_overlay()`, and `is_menu_bar()` so the app/chrome can classify nodes.
- **CTL-009**: `UiNode` SHALL support drag-and-drop: `on_drag_start(event) -> DragPayload | None`,
  `on_drag_end(accepted)`, `accepts_drop(payload)`, `on_drag_enter(payload)`,
  `on_drag_leave(payload)`, `on_drop(payload, pos)`.
- **CTL-010**: `UiNode.handle_event(event, app, theme)` SHALL handle one normalized `GuiEvent` and
  return whether it was consumed; `on_event_capture` / `on_event_bubble` SHALL be capture/bubble
  phase hooks; `handle_routed_event` SHALL handle focus-routed events.
- **CTL-011**: `UiNode` SHALL support per-frame `update(dt_seconds)` and focus-activation visuals
  (`reconcile_hover`, `reconcile_press`, `begin/end_focus_activation_visual`, `should_arm_focus_activation_for_event`).
- **CTL-012**: `UiNode` SHALL support phased drawing: `draw_screen_phase(...)` (screen lifecycle)
  and `draw_window_phase(...)` (window lifecycle) on top of the base `draw(surface, theme)`.
- **CTL-013**: `UiNode.preferred_size(available_w, available_h)` (alias `measure(...)`) SHALL return
  the node's natural `(width, height)` given constraints, matching the `LayoutPass` protocol.
- **CTL-014**: `UiNode` SHALL support state capture/restore for persistence/replay:
  `capture_state()` / `restore_state(state)` (JSON-safe interactive value) and
  `capture_subtree_state()` / `restore_subtree_state(state)` (nested tree).
- **CTL-015**: `UiNode` SHALL support scoped theming: `attach_scoped_theme(scoped)`,
  `detach_scoped_theme()`, `resolve_theme(base)`, `nearest_scoped_theme()`.
- **CTL-016**: `UiNode.set_active(value)` SHALL be the hook for controls with active-state
  semantics (e.g. the focused/active window).
- **CTL-017**: `UiNode` SHALL expose `set_display_scale(scale)` to stamp the app-level display
  scale (virtual-resolution units → physical pixels) onto the node and its subtree; `add_child`
  SHALL inherit the parent's display scale before invoking the child's `on_mount`, so controls
  whose drawing space is resolution-independent can derive their virtual dimensions from it.

### 3.2 Input controls (`controls/input`)

- **CTL-050**: `ButtonControl` SHALL be a clickable push button with a replaceable `on_click`
  callback; `ImageButtonControl` SHALL render state-specific bitmaps (idle/hover/armed).
- **CTL-051**: `ToggleControl` SHALL be a two-state toggle (`pushed`) with a replaceable
  `on_toggle(bool)` callback; `ButtonGroupControl` SHALL be mutually-exclusive grouped buttons
  (group registry, activation callback).
- **CTL-052**: `SliderControl` SHALL be a single-value slider with capture-locked drag,
  `normalized` 0–1 access, and `set_value`/`adjust_value` with clamp + `on_change` callback;
  `RangeSliderControl` SHALL be a two-handle range slider (`low_value`/`high_value`).
- **CTL-053**: `SpinnerControl` SHALL be a numeric spinner with up/down buttons, keyboard, and
  scroll-wheel input (`increment`/`decrement`); `set_value` SHALL NOT fire `on_change`.
- **CTL-054**: `TextInputControl`/`TextAreaControl` SHALL be text input controls (single-line /
  multi-line) with caret/selection, `select_all`, formatter/mask support, and pixel↔char-index
  mapping (`get_char_index_at_pixel`/`get_pixel_for_char_index`); `set_value` SHALL NOT fire
  `on_change`, `set_value_with_cursor` SHALL preserve an explicit cursor.
- **CTL-055**: `DropdownControl` SHALL open a list overlay on click (`DropdownOption`s,
  `selected_index`); `SplitButtonControl` SHALL be a primary action plus an attached dropdown of
  alternate actions (`SplitButtonOption`s).
- **CTL-056**: `ColorPickerControl` SHALL be an interactive HSV color picker (`color` as RGB);
  `DatePickerControl` SHALL be a date field with an inline calendar popup; `TimePickerControl`
  SHALL be an hour/minute picker with spin buttons.
- **CTL-057**: `ChipInputControl` SHALL be a multi-value tag/chip input (`values`,
  `add_value`/`remove_value`/`clear`, `max_values`), enabling text input only when focused.
- **CTL-058**: `ScrollbarControl` SHALL be a viewport scrollbar with captured handle drag and wheel
  stepping (`scroll_fraction`, `set_offset`/`adjust_offset` with clamp + callback).
- **CTL-059**: `WindowToggleButtonControl` SHALL be a specialized toggle for managed window
  controls in the task panel.

### 3.3 Display controls (`controls/display`)

- **CTL-090**: `LabelControl` SHALL be a simple text label (`text`, `font_role`, `font_size`,
  `align`) whose `preferred_size` is the rendered text size; labels SHALL NOT steal mouse focus.
- **CTL-091**: `RichLabelControl` SHALL be a read-only multi-line label with automatic word wrapping.
- **CTL-092**: `ImageControl` SHALL render an image from a path or `pygame.Surface` with optional
  scaling and disabled-state rendering; `AnimatedImageControl` SHALL render a `FrameAnimation`
  advanced by `tick(dt)`.
- **CTL-093**: `ProgressBarControl` SHALL be a horizontal/vertical progress bar (`value` 0–1,
  `indeterminate` mode, `orientation`), bindable to an `ObservableValue[float]`, with a marquee
  animation advanced by `tick(dt)`.
- **CTL-094**: `BreadcrumbControl` SHALL be a horizontal breadcrumb path (`BreadcrumbItem`s,
  `push`/`pop`/`navigate_to(index)`); `ArrowBoxControl` SHALL be an arrow button with optional
  repeat-while-held; `FrameControl` SHALL be a decorative frame (`border_width`).

### 3.4 Chrome controls (`controls/chrome`)

- **CTL-120**: `WindowControl` SHALL be the window node: title bar, content area, lower/hide
  controls, active state, drag handling (`on_titlebar_drag_start/update/end`), and visibility
  transitions (`begin_visibility_transition`, `ensure_visibility_transition_controller`).
- **CTL-121**: `WindowPresenter` SHALL be the presenter/controller for a `WindowControl`, with
  lifecycle hooks (`on_attach`/`on_detach`/`on_create`/`on_show`/`on_hide`/`on_close`/`on_resize`)
  and per-frame `before_update`/`after_update`; it SHALL own window-level event handling before
  child dispatch.
- **CTL-122**: `MenuStripControl` SHALL be a unified menu strip for static entries and dynamic
  Scene/Window menus (`MenuEntry`s, `SceneMenuOptions`, `WindowMenuOptions`), with flyout sub-menus
  (`_FlyoutPanel`).
- **CTL-123**: `ToolbarControl` SHALL be a horizontal toolbar of `ToolbarItem`s with separators and
  per-item enable by `action_id`; `StatusBarControl` SHALL be a thin status bar of named
  `StatusSlot`s (`set_slot_text`/`get_slot_text`).
- **CTL-124**: `TaskPanelControl` SHALL be a task panel with optional auto-hide animation and child
  position parenting (`set_auto_hide`, `set_hidden_peek_pixels`, `snap_to_lowered`,
  `add_focus_control`, `set_focus_mode`).
- **CTL-125**: `PropertyInspectorPanel` SHALL render the groups/properties of a
  `PropertyInspectorModel` (`set_model`, `refresh`, `selected_property`);
  `NotificationPanelControl` SHALL render a `NotificationCenter` log.
- **CTL-126**: `WindowControl.dispatch_content_mouse_event(event, app, theme)` SHALL map
  the event into window-natural coordinates, force the target phase, dispatch it to the
  content children, and return whether a content control consumed it.

### 3.5 Composite controls (`controls/composite`)

- **CTL-160**: `PanelControl` SHALL be a container control that owns child controls, with
  `add`/`add_at`/`remove`/`clear_children`, child/window counts, `set_constraints(constraint_layout)`,
  and split screen/window draw phases.
- **CTL-161**: `ScrollViewControl` SHALL be a clipped scrollable container (`scroll_x`/`scroll_y`,
  `set_scroll`/`scroll_by` with clamping, `set_content_size`), adding children at content-local
  positions.
- **CTL-162**: `SplitterControl` SHALL be a two-pane layout with a draggable divider (`ratio`,
  `axis`, `pane_a_rect`/`pane_b_rect`/`divider_rect`).
- **CTL-163**: `ExpanderControl` SHALL be a collapsible container with a clickable header (`title`,
  `expanded`, animated `body_height`, `toggle`).
- **CTL-164**: `DockWorkspacePanel` SHALL render a `DockWorkspace` as an interactive tab strip
  (`active_pane_id`, `switch_pane`); `OverlayPanelControl` SHALL be a panel intended for overlay
  rendering (`is_overlay`).
- **CTL-165**: `ErrorBoundary` SHALL be a transparent wrapper that isolates errors from its child
  (`has_error`, `error`, `recover`) so a failing child does not crash the scene.
- **CTL-166**: `PanelControl` SHALL route a left press on a scaled-down window to the window
  content controls first; when a control consumes it, the control operates immediately
  (press and release register without a hold), the window becomes active, and the window
  SHALL NOT grow; when no control consumes it, the window SHALL consume the press and
  become active without growing. A titlebar press SHALL fall through to the chrome
  drag path so a scaled window remains draggable for reordering; a titlebar press SHALL
  focus/activate the window immediately, but SHALL only raise and reorder once pointer
  movement passes the drag threshold, so a titlebar click leaves the layout and z-order
  unchanged.
- **CTL-167**: RETIRED — double-click window activation was removed. No click sequence grows
  or top-snaps a window: a second click within the old interval is an ordinary click
  (over a control it operates the control again; over the body or titlebar it repeats the
  single-click gesture). Window activation is single-click only (see CTL-166).

### 3.6 Data controls & virtualization (`controls/data`)

- **CTL-190**: `DataGridControl` SHALL be a virtualized multi-column table (`GridColumn`s,
  `GridRow`s, sorting, selected row); `ListViewControl` SHALL be a virtualized list with
  single/multi-select; `TreeControl` SHALL be a hierarchical tree with virtualized rendering
  (`TreeNode`s, expand/collapse); `TabControl` SHALL be a tabbed container (`TabItem`s).
- **CTL-191**: Data controls SHALL support binding to a `CollectionView` via
  `set_collection_view(cv)` / `bind_collection_view(cv, on_refresh)`, auto-updating when the
  collection changes (linking `controls` → `data`).
- **CTL-192**: Virtualization SHALL use `MeasurePolicy` (item height strategy: uniform or variable,
  `MeasureMode`), `VirtualizedWindow` (computes the visible index range from scroll state),
  `RecyclePool` (typed cell recycling), and `VirtualizationCore` (combines window + pool + identity
  tracking, `refresh(scroll_offset, item_count) -> [(index, cell)]`).
- **CTL-193**: Virtualized controls SHALL only render/measure the visible window of items, driven by
  scroll offset and item count, recycling off-screen cells via `RecyclePool`.

### 3.7 Canvas controls (`controls/canvas`)

- **CTL-210**: `CanvasControl` SHALL draw in a logical (virtual-resolution) pixel space: its
  `logical_size` SHALL be derived from the physical rect divided by the app-level display scale
  at mount time, so a feature authoring its geometry against the virtual reference receives the
  same drawing dimensions at any display resolution.
- **CTL-211**: `CanvasControl` SHALL present its virtual buffer scaled to fill the physical rect;
  at display scale 1.0 the logical size equals the rect and the unscaled draw path SHALL be
  byte-identical.
- **CTL-212**: `CanvasControl` SHALL deliver mouse events with `local_pos` mapped into logical
  (virtual) space and SHALL expose `local_to_logical` / `delta_to_logical` conversions, so
  feature hit-math matches the dimensions the feature draws in.
- **CTL-213**: `CanvasControl.set_logical_size` SHALL pin an explicit logical size and opt out of
  the display-scale derivation.

## 4. Operations

- **CTL-020**: Event flow: controls SHALL receive normalized `GuiEvent`s through the
  capture → target → bubble phase chain (`on_event_capture` → `handle_event` → `on_event_bubble`);
  stopping the flow SHALL use the event's `stop_propagation` / `prevent_default` hard-stop signals
  per the dispatch contract in `docs/event_system_spec.md` (step 9).
- **CTL-021**: Update flow: the host SHALL advance control animations and active-state visuals via
  `update(dt_seconds)` (and `tick(dt)` where exposed) each frame; controls SHALL NOT run their own
  timers or threads for UI animation (background work belongs to `scheduling/`).
- **CTL-022**: Draw flow: controls SHALL draw via `draw(surface, theme)` within the frame's draw
  phase; window chrome and scene content SHALL draw through `draw_window_phase` /
  `draw_screen_phase` so lifecycle ordering is preserved.
- **CTL-023**: Layout integration: within a laid-out container, the layout engine SHALL own child
  position/size via measure (`preferred_size`) / arrange (`set_rect`); controls SHALL honor the rect
  they are given. Self-positioning via `set_pos`/`resize` applies only outside a layout-owned
  container.
- **CTL-024**: Focus routing: keyboard events SHALL reach the focused control via
  `handle_routed_event`; controls whose `accepts_focus()` is false SHALL NOT receive keyboard
  routing.
- **CTL-025**: For a control-consuming press on a scaled-down window, `PanelControl` SHALL
  deliver the matching release immediately through the normal capture → target dispatch
  route; the release SHALL NOT be withheld for any disambiguation interval.

## 5. Invariants

- **CTL-040**: Every control SHALL be a `UiNode` and SHALL honor the `UiNode` contract (geometry,
  tree, focus, events, draw phases, state capture).
- **CTL-041**: `set_value`-style programmatic setters SHALL NOT fire `on_change` callbacks (only
  user interaction fires them), preventing feedback loops.
- **CTL-042**: Informational controls (`LabelControl`, `RichLabelControl`, `FrameControl`) SHALL NOT
  accept mouse focus (`accepts_mouse_focus()` false).
- **CTL-043**: State capture/restore SHALL be JSON-safe (no live objects) so it survives
  persistence/replay.
- **CTL-044**: `ErrorBoundary` SHALL isolate child errors; a failing child SHALL NOT crash the scene.
- **CTL-045**: Virtualized controls SHALL render only the visible item window and recycle off-screen
  cells.
- **CTL-046**: Window chrome (`WindowControl`) SHALL route title-bar/lower/hide control requests
  through explicit consume methods (`consume_titlebar_control_requests`, etc.) rather than ad-hoc
  event dispatch.
- **CTL-047**: A control's scroll state and margins must be authored in **design (natural) pixels**
  and projected into a scaled draw through the shared scaling core; a control MUST NOT convert
  coordinates or apply a zoom factor itself.
- **CTL-048**: Scrollbar geometry (track, thumb length, travel) SHALL be computed in design units
  and projected once per draw, so a thumb keeps the same fraction of its track at every ratio and
  sits flush with the track's ends at end-of-scroll.
- **CTL-049**: Virtualized lists SHALL reveal the end of their content when scrolled to the end:
  the drawn offset is clamped to the content as drawn, never left short of the last row.
- **CTL-060**: Pointer capture SHALL NOT outlive the visibility of its owner; capture whose owner
  (or an ancestor) stops being shown is released before the next event is dispatched.
- **CTL-061**: A canvas' derived logical size SHALL be stable after mount: later rect changes
  (e.g. window render zoom temporarily scaling the control's rect) SHALL NOT reallocate the
  logical buffer; presentation adapts to the rect while the buffer keeps the mount-time logical
  size.

## 6. Relationships

- **CTL-200**: `controls` SHALL depend on `events` (`GuiEvent`), `focus` (focusability), `layout`
  (`LayoutPass`, constraints), `theme` (`ColorTheme`, `ScopedTheme`), `graphics` (`DrawContext`,
  bitmaps), and `data` (`ObservableValue`, `CollectionView`, `InvalidationTracker`). It SHALL NOT
  import `app/`, `features/`, or `overlays/`.
- **CTL-201**: Consumed by `app` (scene roots, window management), `overlays` (dropdown/dropdown-list
  overlays, notification panel), and `features` (showcase assembly).
- **CTL-202**: `UiNode.handle_event` / `on_event_capture` / `on_event_bubble` are invoked by the
  event dispatch chain (events → focus → controls), forming the capture/target/bubble phases.

## 7. Development Notes

- `controls/` is the largest subsystem (48+ control classes). Several controls embed overlay
  behavior (`DropdownControl` opens a list overlay, `DatePickerControl` an inline calendar); the
  boundary between "control opens overlay" and `overlays/` responsibility should be pinned.
- `WindowControl` and `WindowPresenter` are chrome-heavy; confirm whether window *management*
  (z-order, stacking, activation policy) lives in `app/` while `WindowControl` is just the node.
- The shared base mixins (`_HoverPressControlBase`, `_FocusActivatableControlBase`, etc.) encode
  interaction visuals; verify they are consistently applied and not duplicated per control.
- `TabControl` is in `controls/data` but is a general container; its placement next to data-bound
  controls may be historical.
- Virtualization (`VirtualizationCore`/`RecyclePool`/`MeasurePolicy`) is a reusable engine; confirm
  it is shared by `DataGridControl`/`ListViewControl`/`TreeControl` rather than reimplemented.
- Scaled-window clicks operate controls immediately: the double-click window-gesture
  arbitration was retired (CTL-167), so a control-consuming press is never held for
  disambiguation and its release flows through the normal capture → target dispatch route
  like a full-scale window click.
- Window chrome scales through the canvas `render_zoom` during buffered animation. Controls
  that still draw design-pixel text or geometry directly (instead of resolving through the
  scaled theme/factory) can render oversized inside a scaled window; audit those controls
  before relying on window scaling for them.
- Resolution independence: the display scale is derived in `app/` from the configured virtual
  resolution and stamped scene → nodes; `UiNode.set_display_scale` (CTL-017) carries it down the
  tree and `CanvasControl` (CTL-210..213, invariant CTL-061) consumes it. `CanvasViewport` is
  standalone pan/zoom math over logical coordinates and carries no scale of its own.
- Claim IDs: 001-017 `UiNode`, 020-025 operations, 040-049 + 060-061 invariants, 050-059 input,
  090-094 display, 120-126 chrome, 160-167 composite, 190-193 data, 200-202 relationships,
  210-213 canvas.