# Overlays — System Intent

| | |
| --- | --- |
| Package | `gui_do/overlays/` |
| Tier | 8 (overlays and transient UI) |
| Claim prefix | `OVL` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §1–§3 |

## 1. Purpose

The overlays system owns **transient popup UI drawn above the scene graph**: the command palette,
context menus, modal dialogs, file dialogs, toasts, tooltips, drag-and-drop sessions, cursor
resolution, clipboard/transfer data exchange, menu-bar contributions, shortcut help, notifications,
popup placement, and window resize handling. Its intent is to give every "temporary, above-the-scene"
interaction one home (`OverlayManager` as the foundation) so popups are consistent, dismissible, and
do not pollute the persistent scene graph.

## 2. Scope & Boundaries

**In scope:**

- Foundation: `OverlayManager` (+ `OverlayRecord`, `OverlayHandle`).
- Popup UI: `CommandPaletteManager`, `ContextMenuManager`, `DialogManager`, `FileDialogManager`,
  `ShortcutHelpOverlay`, `MenuBarManager`.
- Transient feedback: `ToastManager`, `TooltipManager`, `NotificationCenter`.
- Interaction: `DragDropManager`, `CursorManager`, `ClipboardManager`, `TransferManager`.
- Geometry/resize: `PopupPlacement` (`Side`, `Alignment`, `PlacementResult`), `ResizeManager`.

**Out of scope (owned elsewhere):**

- Persistent scene content → `controls/` + `app/`.
- Action definitions → `actions/` (`ACT`). Event bus → `events/` (`EVT`).
- Tweening used by toasts → `scheduling/` (`SCH`).

## 3. Core Abstractions

- **OVL-001**: `OverlayManager` SHALL manage transient overlay controls drawn above the scene
  graph: `show(owner_id, control, dismiss_on_outside_click)`, `hide`, `hide_all`, `has_overlay`,
  `overlay_count`.
- **OVL-002**: `OverlayManager.draw(...)` SHALL draw all overlay controls in registration order
  (bottom to top); `route_event(...)` SHALL route an event to overlays and return true only if
  consumed.
- **OVL-003**: `OverlayManager` SHALL support focus-blur dismissal (`dismiss_for_focus`) and
  outside-click dismissal (`dismiss_on_outside_click`).
- **OVL-004**: `CommandPaletteManager` SHALL be a list-based command palette backed by
  `OverlayManager`: `register(CommandEntry)`, `register_action_registry(...)`, `show(...) -> handle`,
  `hide`, `bind_toggle_key(...)`, `set_on_entry_selected(...)`.
- **OVL-005**: `ContextMenuManager` SHALL build and display context menus via `OverlayManager`:
  `show(pos, items)`, `show_actions(pos, action_registry)`, `dismiss`/`dismiss_all`.
- **OVL-006**: `DialogManager` SHALL create and manage modal dialogs using `OverlayManager`:
  `show_alert`/`show_confirm`/`show_prompt`, `dismiss`/`dismiss_all`, `active_count`.
- **OVL-007**: `FileDialogManager` SHALL provide modal file-open and file-save dialogs:
  `show_open(opts)`/`show_save(opts) -> handle` (`FileDialogOptions`).
- **OVL-008**: `DragDropManager` SHALL manage drag-and-drop sessions within a scene:
  `route_event(event, scene, app)`, `cancel`, `draw`; `DragPayload`.
- **OVL-009**: `CursorManager` SHALL be a priority-stack cursor resolver: `push(shape, priority) ->
  handle`, `update(...)` (resolve winning cursor and apply), `reset(...)`; `CursorShape` SHALL be
  backed by `pygame.SYSTEM_CURSOR_*`.
- **OVL-010**: `ToastManager` SHALL be an app-level service for transient toast notifications:
  `show`/`show_persistent`/`dismiss`/`dismiss_all`, `suspend_for_scene`/`restore_for_scene`,
  `update(dt, tweens)`.
- **OVL-011**: `TooltipManager` SHALL be an app-level service for hover-triggered tooltips:
  `register(node, text, delay_ms) -> handle`, `update(dt, hovered_node_id)`, `draw(...)` near pointer.
- **OVL-012**: `TransferManager` SHALL coordinate clipboard-like and drag-like in-process data
  exchange: clipboard (`TransferData`), drag (`begin_drag`/`current_drag`/`end_drag`),
  `copy_drag_to_clipboard`.
- **OVL-013**: `MenuBarManager` SHALL manage top-level menu entries contributed by features:
  `register_menu`/`register_actions`, `build(control_id, app) -> MenuStripControl`.
- **OVL-014**: `NotificationCenter` SHALL be a persistent, bounded activity log backed by the
  `EventBus`: `subscribe(topic)`, `add(record)`, `mark_read`/`mark_all_read`, `clear`, `all_records`.
- **OVL-015**: `PopupPlacement` SHALL be a reusable popup placement descriptor:
  `compute(anchor_rect, popup_size, screen_bounds) -> PlacementResult` (`Side`/`Alignment`).
- **OVL-016**: `ResizeManager` SHALL be a centralized handler for window resize events:
  `register_layout(...)`, `on_resize(callback)`, `notify_resize(...)`, `size`.

## 4. Operations

- **OVL-020**: `OverlayManager.show(owner_id, control, dismiss_on_outside_click)` SHALL register and
  show an overlay, replacing any existing overlay for that `owner_id`.
- **OVL-021**: `OverlayManager.anchor_position(control_size, target_rect, side, align)` SHALL compute
  the overlay top-left position anchored to `target_rect`.
- **OVL-022**: `CommandPaletteManager.register_action_registry(...)` SHALL register entries projected
  from an `ActionRegistry` (linking `overlays` → `actions`).
- **OVL-023**: `ContextMenuManager.show_actions(pos, action_registry)` SHALL display a context menu
  built from an `ActionRegistry` projection.
- **OVL-024**: `CursorManager.push(shape, priority)` SHALL register a cursor request and return a
  handle; `release()` SHALL remove the request so a lower-priority request takes over.
- **OVL-025**: `ToastManager.update(dt, tweens)` SHALL advance toast timers and remove expired ones;
  `suspend_for_scene`/`restore_for_scene` SHALL save/restore toasts across scene switches.
- **OVL-026**: `TooltipManager.update(dt, hovered_node_id)` SHALL advance hover and dismiss timers;
  `draw(...)` SHALL render the active tooltip near the pointer.
- **OVL-027**: `TransferManager.begin_drag(data)`/`end_drag()` SHALL manage drag payloads;
  `copy_drag_to_clipboard` SHALL copy the drag to the clipboard.
- **OVL-028**: `PopupPlacement.compute(anchor_rect, popup_size, screen_bounds)` SHALL compute the best
  popup rect given the anchor and screen bounds (flip/clamp to stay on-screen).
- **OVL-029**: `CommandPaletteManager.contains_point(pos)` SHALL report whether *pos* lies
  within the open palette panel; it SHALL return false while the palette is closed.

## 5. Invariants

- **OVL-040**: Overlays SHALL be drawn above the scene graph, in registration order (bottom to top).
- **OVL-041**: Overlays SHALL be transient and dismissed via outside click, focus blur, or explicit
  hide; they SHALL NOT persist in the scene graph.
- **OVL-042**: Modal dialogs (`DialogManager`, `FileDialogManager`) SHALL block interaction with the
  underlying scene while open.
- **OVL-043**: `CursorManager` SHALL resolve the highest-priority active cursor request; `release`
  reverts to a lower priority.
- **OVL-044**: `ToastManager` scene suspension SHALL save and restore toasts across scene switches
  (toasts are per-scene).
- **OVL-045**: `NotificationCenter` SHALL be bounded (no unbounded growth) and backed by `EventBus`.
- **OVL-046**: `PopupPlacement` SHALL keep popups within screen bounds (flip/clamp).

## 6. Relationships

- **OVL-050**: `overlays` SHALL depend on `controls` (`OverlayPanelControl`, `MenuStripControl`),
  `events`, `actions` (`ActionRegistry` projection), `theme`, `graphics`, `scheduling`
  (`TweenManager` for toasts), and `data` (`EventBus` for `NotificationCenter`). It SHALL NOT import
  `app/` or `features/`.
- **OVL-051**: Consumed by `app` (`OverlayManager` is an app service), `controls` (dropdowns/dialogs
  use overlays), and `features` (menu contributions via `MenuBarManager`).
- **OVL-052**: `overlays` is the home for all transient popup/overlay UI: command palette, context
  menus, dialogs, toasts, tooltips, file dialogs, drag ghost, and cursors.

## 7. Development Notes

- `overlays` is the largest "transient UI" subsystem (48 classes). Confirm `OverlayManager` is the
  single foundation and that `CommandPalette`/`ContextMenu`/`Dialog`/`FileDialog` are built on it
  (rather than each having its own overlay stack).
- `DragDropManager` overlaps the `UiNode` drag-and-drop hooks (`controls/base`); clarify the split —
  `UiNode` provides the hooks, `DragDropManager` manages the session.
- `TransferManager` and `ClipboardManager` both handle clipboard-like data; clarify the split
  (in-process transfer vs. system clipboard via `pygame.scrap`).
- `MenuBarManager` builds `MenuStripControl` (`controls/chrome`); confirm the dependency direction
  (`overlays` → `controls` is acceptable).
- `NotificationCenter` is "backed by `EventBus`" (`events/`); confirm it subscribes rather than
  replaces the bus.
- `ResizeManager` registers `ConstraintLayout` (`layout/`); confirm the `overlays` → `layout`
  dependency is acceptable per tier rules.