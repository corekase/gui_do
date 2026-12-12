# Actions — System Intent

| | |
| --- | --- |
| Package | `gui_do/actions/` |
| Tier | 6 (actions) |
| Claim prefix | `ACT` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §3 (determinism) |

## 1. Purpose

The actions system owns **input-to-intent binding**: turning key/pointer events into named
actions through scoped keymaps, a middleware pipeline, canonical action descriptors that
project into multiple UI surfaces (command palette, context menus), persistence-aware
binding tables, and multi-step keyboard chords. Its intent is to decouple "what the user
did" (a key) from "what it means" (an action), so the same action can be triggered from a
shortcut, a menu item, or a command palette entry.

## 2. Scope & Boundaries

**In scope:**

- Keymap resolution: `ActionManager` (scoped + global key/pointer bindings, middleware).
- Action context: `ActionContext` (mutable object through the middleware pipeline).
- Canonical actions: `ActionDescriptor` (one definition shared across UI surfaces),
  `ActionRegistry` (registry + projection into command/menu surfaces).
- Persistence-aware bindings: `InputBinding`, `InputMap` (declare/bind/save/load overrides).
- Chords: `ChordStep`, `KeyChord` (immutable keystroke sequences), `KeyChordManager`.

**Out of scope (owned elsewhere):**

- Key event production/normalization → `events/` (`EVT`).
- Keyboard focus routing → `focus/` (`FOC`).
- Persisting settings to disk → `persistence/` (`PRS`).
- Rendering of menus/command palettes → `controls/` + `overlays/`.

## 3. Core Abstractions

- **ACT-001**: `ActionManager` SHALL resolve key events into named actions across scoped
  keymaps.
- **ACT-002**: `ActionManager` SHALL support scene-scoped bindings (`bind_key` with
  `scene`/`window_only`/`mod`) and global bindings (`bind_global_key`,
  `bind_global_pointer_button`) that are tested **first** in routing — before focus and
  window bindings.
- **ACT-003**: `ActionManager.trigger_from_event(event, app)` SHALL fire matching actions for
  a key event; `trigger_global_key_from_event`/`trigger_global_pointer_from_event` SHALL fire
  the first matching global action.
- **ACT-004**: `ActionManager` SHALL support a middleware pipeline (`ActionMiddleware`) via
  `add/remove/clear_middlewares`; actions SHALL pass through the middleware chain.
- **ACT-005**: `ActionContext` SHALL be a mutable context object passed through the middleware
  pipeline.
- **ACT-006**: `ActionDescriptor` SHALL be one canonical action definition
  (`is_enabled`/`is_checked`/`invoke`) shared across UI surfaces.
- **ACT-007**: `ActionRegistry` SHALL be a registry of canonical actions that project into
  multiple UI surfaces via `command_entries()`/`context_menu_items()`/`to_dict()`;
  `bind_into(action_manager)` SHALL register all actions into an `ActionManager`.
- **ACT-008**: `InputMap` SHALL be a persistence-aware action→key binding table: `declare`
  (default), `bind` (override), `unbind`, `reset_to_default`, `apply` to an `ActionManager`,
  and `save`/`load` user overrides to a `SettingsRegistry`.
- **ACT-009**: `KeyChord` SHALL be an immutable ordered sequence of `ChordStep`s;
  `KeyChordManager` SHALL intercept key events and dispatch multi-step chord actions
  (`process_event` returns true if consumed).
- **ACT-010**: `KeyChordManager` SHALL track in-progress chord state (`is_in_progress`) and
  support `reset(...)` (e.g. on focus loss).

## 4. Operations

- **ACT-020**: `register_action(name, handler)` SHALL register; `unregister`/`has`/
  `registered_actions` SHALL query.
- **ACT-021**: `bind_key(key, action, scene, window_only, mod)` SHALL bind a key to an action;
  `unbind_key(...)` SHALL remove one specific binding and return true if it existed.
- **ACT-022**: Global key bindings SHALL be tested first in routing (before focus/window);
  `trigger_global_key_from_event(...)` SHALL fire the first match.
- **ACT-023**: `bindings_for_action`/`replace_bindings_for_action`/`clear_bindings_for_action`/
  `clear_bindings` SHALL manage binding sets; `binding_count()` SHALL return the total.
- **ACT-024**: `ActionRegistry.declare(action_id, label, callback, category, shortcut)` SHALL
  create and register a descriptor; `invoke(action_id, context, event)` SHALL invoke.
- **ACT-025**: `ActionRegistry.command_entries()`/`context_menu_items()` SHALL project actions
  into command-palette/menu item lists.
- **ACT-026**: `InputMap.save(registry)` SHALL persist non-default (user-overridden) bindings;
  `load(registry)` SHALL restore overrides and return the count.
- **ACT-027**: `KeyChordManager.bind(chord, action)`/`unbind(...)` SHALL register/remove
  chord→action; `process_event(event)` SHALL process and return true if consumed by a chord.
- **ACT-028**: `InputBinding` SHALL be a logical action bound to a physical key (key + mod).

## 5. Invariants

- **ACT-040**: Global key/pointer bindings SHALL be tested **before** focus and window
  bindings (routing precedence: global → window → focus → scene).
- **ACT-041**: Scene-scoped bindings SHALL fire only within their scene; `window_only`
  bindings SHALL fire only when a window is focused.
- **ACT-042**: `KeyChord` SHALL be immutable; in-progress chord state SHALL be reset on focus
  loss.
- **ACT-043**: `InputMap` SHALL persist only user overrides (non-default bindings), not
  defaults.
- **ACT-044**: `ActionDescriptor.is_enabled`/`is_checked` SHALL be evaluated against a context
  at invoke time (dynamic enablement), not cached at registration.

## 6. Relationships

- **ACT-050**: `actions` SHALL depend on `events` (key/pointer events) and `persistence`
  (`SettingsRegistry` via `InputMap`). It SHALL NOT import `controls/`, `app/`, or
  `features/`.
- **ACT-051**: Consumed by `app` (action routing in the event pipeline), `controls`
  (menu/command projection via `ActionRegistry`), and `features` (chord actions).
- **ACT-052**: `ActionManager.trigger_from_event` is invoked from the event-dispatch / focus
  routing chain (events → focus → actions).

## 7. Development Notes

- **Three binding systems coexist**: `ActionManager` keymaps, `InputMap` (persistence-aware),
  and `KeyChordManager` (chords). The intent should clarify how they compose (does
  `InputMap.apply` feed `ActionManager`? do chords wrap actions?). This is the key open
  question for the subsystem.
- `ActionRegistry.bind_into` bridges `ActionRegistry` → `ActionManager`; confirm the projection
  direction and whether `command_entries`/`context_menu_items` are the only projection targets.
- `window_only` binding semantics should be pinned (window focus vs. scene scope) and shared
  with `focus/` and `app/` as one routing-precedence contract (ACT-040).
- `ActionContext` is a mutable bag; consider documenting which fields the middleware pipeline
  is allowed to read/write.