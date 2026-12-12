# Events — System Intent

| | |
| --- | --- |
| Package | `gui_do/events/` |
| Tier | 1 (core infrastructure) |
| Claim prefix | `EVT` |
| Status | `core` |
| Contracts | `docs/event_system_spec.md`, `docs/runtime_operating_contracts.md` §1–§3 |

## 1. Purpose

The events system owns the **canonical event model** of the framework and the
mechanisms that turn raw platform input into dispatchable, routable events. Every
interactive behavior in `gui_do` — pointer, keyboard, wheel, text, gestures, value
changes — flows through the abstractions defined here.

Its intent is to give the runtime exactly one normalized event language (`GuiEvent`),
one conversion gateway, and a small set of input-processing primitives (snapshots,
capture, gesture recognition, interaction tracking) that higher tiers build on.

## 2. Scope & Boundaries

**In scope:**

- The `GuiEvent` model: kinds, phases, fields, propagation/default-prevention flags.
- Normalization from `pygame` events into `GuiEvent`.
- Scoped publish/subscribe for non-input UI events (`EventBus`).
- Per-instance typed signals for control nodes (`Signal`).
- Input processing primitives: per-frame input snapshots, pointer capture, keyboard
  routing policy, gesture recognition, interaction state tracking.
- Value-change notification conventions and typed status-event models.
- Event recording and playback (deterministic replay).

**Out of scope (owned elsewhere):**

- Action/command semantics and hotkey dispatch → `actions/` (`ACT` claims).
- Focus policy and navigation order → `focus/` (`FOC` claims).
- Overlay/modal routing decisions → `overlays/` (`OVL` claims).
- Application-level dispatch orchestration → `app/` (`APP` claims).
- The event system provides primitives; it does not decide *who* receives an event
  beyond the keyboard dispatch policy and capture clamping documented here.

## 3. Core Abstractions

- **EVT-001**: `GuiEvent` SHALL be the canonical event object for all application-level
  dispatch. No subsystem SHALL introduce a parallel canonical event type for
  app-level dispatch.
- **EVT-002**: `EventType` SHALL enumerate the semantic event kinds
  (`PASS`, `QUIT`, `KEY_DOWN`, `KEY_UP`, `MOUSE_BUTTON_DOWN`, `MOUSE_BUTTON_UP`,
  `MOUSE_MOTION`, `MOUSE_WHEEL`, `TEXT_INPUT`, `TEXT_EDITING`). New kinds SHALL be
  added only when no existing kind can express the semantics.
- **EVT-003**: `EventPhase` SHALL model routing as an ordered lifecycle
  `CAPTURE → TARGET → BUBBLE`; dispatchers SHALL tag events with the current phase.
- **EVT-004**: `EventBus` SHALL provide scoped publish/subscribe for **non-input** UI
  events. Input events SHALL NOT be routed through `EventBus`; they follow the
  `GuiEvent` dispatch pipeline.
- **EVT-005**: `Signal` SHALL provide per-instance, typed event descriptors for
  `UiNode` subclasses. Each object instance SHALL own its own signal state; declaring
  a signal on a class SHALL NOT share state across instances.
- **EVT-006**: `InputSnapshot` SHALL be an immutable, build-once-per-frame view of
  pointer and keyboard state. All consumers within one frame SHALL read the same
  snapshot instance.
- **EVT-007**: `InteractionStateMachine` SHALL track widget interaction phases using
  explicitly registered legal transitions. Unregistered transitions SHALL NOT advance
  the machine.
- **EVT-008**: `StatusEventBase` SHALL define a typed, transport-safe status event
  model for status notifications originating outside pointer/keyboard input
  (e.g. feature/business status). Status events SHALL be serializable to and from
  plain payloads.

## 4. Operations

### Normalization

- **EVT-010**: `GuiEvent.from_pygame(event, pointer_pos)` SHALL map `pygame` events
  into normalized `GuiEvent` instances. Unknown `pygame` event types SHALL map to
  `EventType.PASS` (never raise, never drop silently without a `PASS` event).
- **EVT-011**: `EventManager.to_gui_event(...)` SHALL be the single runtime
  conversion gateway: it passes `GuiEvent` instances through unchanged and converts
  everything else. Callers SHALL NOT call `from_pygame` directly in dispatch paths.
- **EVT-012**: Normalization SHALL keep raw pointer coordinates (`raw_pos`, `raw_rel`)
  distinct from logical coordinates (`pos`, `rel`) throughout the pipeline.

### Propagation semantics

- **EVT-013**: `GuiEvent` SHALL support phase re-tagging (`with_phase`) so a single
  event can traverse capture, target, and bubble phases.
- **EVT-014**: `stop_propagation()` SHALL halt further delivery to downstream
  handlers; `prevent_default()` SHALL suppress default handling. Dispatchers SHALL
  treat both flags as hard stops once set.
- **EVT-015**: `clone()` SHALL produce an event whose propagation flags are
  independent: mutating `propagation_stopped` or `default_prevented` on the clone
  SHALL NOT affect the original, and vice versa.

### Bus and signals

- **EVT-016**: `EventBus` subscriptions SHALL optionally carry a scope string;
  `unsubscribe_scope(scope)` SHALL remove every subscription with that scope and
  return the count removed. Scopes SHALL be usable for lifecycle-bound bulk cleanup.
- **EVT-017**: `EventBus.once(...)` SHALL deliver at most one event and then
  auto-unsubscribe.
- **EVT-018**: `Signal.connect(...)` SHALL return a disconnectable
  `SignalConnection` handle; `connect_once(...)` SHALL fire exactly once then
  auto-disconnect; disconnecting an unconnected callback SHALL be a no-op.

### Input processing

- **EVT-019**: `KeyboardManager` SHALL route key events with focused-window-first
  dispatch: the focused window's handler is offered the event before any
  screen-level fallback handler.
- **EVT-020**: `PointerCapture` SHALL be single-owner: `begin(owner_id, lock_rect)`
  acquires capture, `end(owner_id)` releases only when the owner matches,
  `force_release()` releases unconditionally, and `clamp(pos)` SHALL constrain
  coordinates to the active lock rect while capture is active.
- **EVT-021**: `InputSnapshot.build(...)` SHALL assemble pointer/keyboard state from
  a `GuiEvent` sequence plus the previous frame's snapshot, and SHALL distinguish
  held, just-pressed, and just-released states for buttons and keys.
- **EVT-022**: `GestureRecognizer` SHALL be frame-driven (`update(dt_seconds)` once
  per frame) and SHALL recognize double-click, long-press, and swipe from
  `GuiEvent` sequences; `reset()` SHALL clear all pending gesture state.
- **EVT-023**: `InteractionStateMachine.handle_event(ctx)` SHALL advance state only
  through registered `InteractionTransition`s; an event with no legal transition
  SHALL leave the phase unchanged. `reset()` SHALL return to a phase without firing
  transitions or callbacks.

### Recording and replay

- **EVT-024**: `EventRecorder` SHALL capture `GuiEvent` sequences for later replay;
  recordings SHALL be persistable to and loadable from JSON; `EventPlayback` SHALL
  advance by `dt_seconds` per frame and SHALL report progress as a 0.0–1.0 fraction.

### Value changes and status

- **EVT-025**: Value/offset change notifications SHALL carry a `ValueChangeReason`
  source tag; untagged change notifications SHALL NOT be part of the contract.
  `dispatch_value_change` SHALL invoke the callback with `(value, reason)`.

## 5. Invariants

- **EVT-030**: All application-level routing SHALL be `GuiEvent`-based. Raw
  `pygame` events SHALL NOT cross the normalization boundary, except as the
  `source_event` reference attached for provenance.
- **EVT-031**: `propagation_stopped` and `default_prevented` SHALL be the only
  mechanisms for halting dispatch; no subsystem SHALL implement ad-hoc event
  filtering that bypasses these flags.
- **EVT-032**: Within a single frame, all snapshot consumers SHALL observe a
  consistent input state; `InputSnapshot` SHALL NOT be mutated after construction.
- **EVT-033**: Quit handling SHALL occur early in the dispatch flow, before
  interactive routing consumes the event.

## 6. Relationships

- **EVT-040**: The events system SHALL depend on `pygame` only at the normalization
  edge (`from_pygame`, `source_event`). No `pygame` event type SHALL be required by
  consumers of the normalized model.
- **EVT-041**: Consumed by: `app` (dispatch orchestration per
  `docs/event_system_spec.md` "Runtime Dispatch Flow"), `controls` (signals,
  gestures, interaction states), `focus` (keyboard dispatch), `actions` (input
  mapping), `overlays` (pointer capture, hover chains).
- **EVT-042**: The events system SHALL NOT import from `controls`, `focus`,
  `actions`, `overlays`, or `app`. Tier-1 modules depend only on tier-0 and external
  libraries.

## 7. Development Notes

- `keyboard_manager`, `pointer_capture`, and `status_event_base` are currently not
  re-exported from the `gui_do` root; they are effectively internal. Whether they
  become public API is an open question for `ROOT` claims.
- `EventBus` is intentionally a flat scoped bus; hierarchical topic trees are not
  documented intent.
- Drag-and-drop event semantics live in `overlays/drag_drop_manager`, not in
  `EventType`; if DnD needs canonical kinds, EVT-002 governs the addition.
- `StatusEventBase` is the intended model for demo-side status events (e.g. the
  Mandelbrot demo's status event); demo subclasses SHALL follow its payload
  serialization contract.