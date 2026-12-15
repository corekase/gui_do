# Focus — System Intent

| | |
| --- | --- |
| Package | `gui_do/focus/` |
| Tier | 5 (focus) |
| Claim prefix | `FOC` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §3 (determinism) |

## 1. Purpose

The focus system owns **keyboard focus**: which node currently receives keyboard input, how
focus moves (Tab cycling, directional movement, window cycling), how focus is constrained to
scopes (traps), and how focus is visually indicated. Its intent is to decouple keyboard focus
from window activation and to make focus traversal deterministic and revalidatable (a removed
or disabled focused node must not leave focus dangling).

## 2. Scope & Boundaries

**In scope:**

- Focus tracking: `FocusManager` (set/clear/route/cycle/revalidate, focus-change listeners).
- Traversal rings: `FocusRing` (bounded ring with trap/chain semantics).
- Containment scopes: `FocusScope`, `FocusScopeManager` (stack of scopes, directional move).
- Visual indication: `FocusVisualizer` (focus hints, window-focus hint).
- Specialized cycling: `WindowFocusManager` (Ctrl+Tab window cycling),
  `TaskPanelFocusManager` (task-panel keyboard-only cycling).

**Out of scope (owned elsewhere):**

- Key event production/normalization → `events/` (`EVT`).
- Which nodes are focusable (focusability policy) → `controls/` (`CTL`).
- Window management/activation → `app/` (`APP`).
- Action dispatch from keys → `actions/` (`ACT`).

## 3. Core Abstractions

- **FOC-001**: `FocusManager` SHALL track keyboard focus **independently from window
  activation**.
- **FOC-002**: `FocusManager.set_focus(node, via_keyboard)` SHALL set focus; `clear_focus()`
  SHALL clear it; `focused_node`/`focused_control_id` SHALL query.
- **FOC-003**: `FocusManager.route_key_event(event, app)` SHALL route a key event to the
  focused node (keyboard-driven navigation).
- **FOC-004**: `FocusManager.cycle_focus(scene, forward, window)` SHALL move focus to the
  next/previous focusable node (Tab cycling).
- **FOC-005**: `FocusManager.revalidate_focus(...)` SHALL move focus when the focused node is
  no longer focusable (to the nearest focusable node, or clear).
- **FOC-006**: `FocusRing` SHALL be a bounded focus-traversal ring with optional trap and
  chain semantics: `advance(current_id, forward)`, `first_focusable`, and
  append/insert/remove/clear/replace.
- **FOC-007**: `FocusScope` SHALL be a named focus-containment scope rooted at a `UiNode`;
  `FocusScopeManager` SHALL be a stack-based manager for containment zones (push/pop/
  pop_top/pop_all, `active_scope`, `is_constrained`).
- **FOC-008**: `FocusScopeManager.move_focus_in_direction(direction, scene)` SHALL move focus
  to the nearest focusable node in that direction.
- **FOC-009**: `FocusVisualizer` SHALL manage visual focus indicators (hints) and draw them
  per scene root / per window.
- **FOC-010**: `WindowFocusManager` SHALL manage Ctrl+Tab window-cycling focus and its visual
  hint: `cycle(scene, forward)`, `focused_window`, `revalidate`.
- **FOC-011**: `TaskPanelFocusManager` SHALL own keyboard-only focus cycling for the scene
  task panel: toggle/enter/exit/cycle/revalidate, `should_exit_for_pointer_event`.

## 4. Operations

- **FOC-020**: `set_focus(...)` SHALL mark the node focused; `via_keyboard=True` SHALL enable
  the keyboard focus hint; `show_keyboard_hint_for_current_focus`/`should_draw_focus_hint`
  SHALL control hint visibility.
- **FOC-021**: `set_focus_by_id(scene, control_id)` SHALL find the first focusable node with
  that `control_id` in *scene* and focus it.
- **FOC-022**: `restore_remembered_focus_for_window(scene, window)` SHALL restore the focused
  control remembered for *window*.
- **FOC-023**: `add/remove_focus_change_listener(...)` SHALL register/unregister a listener
  called on focus change `(old, new)`.
- **FOC-024**: `FocusRing.advance(current_id, forward)` SHALL return the next node id in the
  traversal direction; `first`/`last` SHALL return the endpoints.
- **FOC-025**: `FocusScopeManager.push(root, scope_id)` SHALL push a new scope; `pop`/
  `pop_top` SHALL remove; `pop_all` SHALL restore unconstrained Tab traversal;
  `is_constrained` SHALL be true when at least one scope is active.
- **FOC-026**: `FocusVisualizer.draw_hints(surface, theme)` SHALL draw the focus hint for the
  currently focused node; `draw_window_focus_hint(...)` SHALL draw the Ctrl+Tab window-focus
  hint.
- **FOC-027**: `WindowFocusManager.cycle(scene, forward)` SHALL cycle window focus through
  visible windows and SHALL apply the top-centre snap action to each selected window;
  `revalidate(...)` SHALL advance when the focused window is no longer valid.
- **FOC-028**: `TaskPanelFocusManager.toggle/enter/exit(...)` SHALL enter/exit task-panel focus
  mode; `should_exit_for_pointer_event(event, app)` SHALL decide whether a pointer event exits
  the mode.

## 5. Invariants

- **FOC-040**: Keyboard focus SHALL be tracked independently from window activation (a window
  can hold keyboard focus while not the active window, and vice versa).
- **FOC-041**: When the focused node is removed or disabled, focus SHALL be revalidated
  (moved to the nearest focusable node, or cleared) — focus SHALL NOT dangle.
- **FOC-042**: The focus hint SHALL be drawn only when focus was set via keyboard
  (keyboard-only visual hint).
- **FOC-043**: While an active `FocusScope` exists, Tab traversal SHALL be constrained within
  that scope (trap); `pop_all` SHALL restore unconstrained traversal.
- **FOC-044**: Window focus cycling (Ctrl+Tab) SHALL cycle only visible windows and SHALL
  revalidate on invalidation.

## 6. Relationships

- **FOC-050**: `focus` SHALL depend on `events` (key routing), `controls` (`UiNode`
  focusability), and `app` (scene/window). It SHALL NOT import `features/` or `overlays/`.
- **FOC-051**: Consumed by `controls` (focusable nodes), `app` (focus routing in the event
  pipeline), and `overlays`/`graphics` (focus visualizer draws in the overlay phase).
- **FOC-052**: `FocusManager.route_key_event` is invoked from the event-dispatch / action
  routing chain (events → focus → actions).

## 7. Development Notes

- `TaskPanelFocusManager` is highly task-panel-specific; it may belong in `features/` or
  `overlays/` rather than the generic focus subsystem. Review against `docs/architecture.md`.
- `FocusVisualizer` draws "dashed rectangles"; the visual style should be theme-driven —
  verify the dash color/width come from tokens, not constants.
- "Remembered focus" per window (`restore_remembered_focus_for_window`) implies focus memory
  across window switches; confirm where that memory is stored (app? focus?) and pin it.
- `move_focus_in_direction` uses string directions; consider an enum for determinism.