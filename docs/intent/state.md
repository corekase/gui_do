# State — System Intent

| | |
| --- | --- |
| Package | `gui_do/state/` |
| Tier | 10 (state) |
| Claim prefix | `STA` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §1–§3 |

## 1. Purpose

The state system provides **application state management**: a centralised reactive state store with
selectors, a bounded undo/redo command history with transactions, formal state machines (flat and
hierarchical), and a named-route navigation `Router`. Its intent is to give the app and features one
place to hold state, undo/redo actions, model behaviour as explicit machines, and navigate between
scenes by named route.

## 2. Scope & Boundaries

**In scope:**

- State store: `AppStateStore`, `StateSelector`, `StateTransaction`, `StatePatch`.
- Undo/redo: `Command` (protocol), `CommandTransaction`, `CommandHistory`, `UndoContextManager`.
- State machines: `StateMachine`, `HierarchicalStateMachine`.
- Navigation: `Router`, `RouteEntry`, `NavigationGuard`.

**Out of scope (owned elsewhere):**

- Reactive observables → `data/` (`DATA`). Scene graph → `app/` (`APP`).
- Feature orchestration → `features/` (`FEAT`).

## 3. Core Abstractions

- **STA-001**: `AppStateStore` SHALL be a centralised application state store: `dispatch(patch)`
  (apply + notify subscribers), `select(extractor, depends_on) -> StateSelector`,
  `subscribe(key, callback)`, `snapshot`/`restore`, `get(key, default)`.
- **STA-002**: `StateSelector` SHALL be a derived reactive view of a slice of `AppStateStore`:
  `value`, `subscribe(callback)`.
- **STA-003**: `StateTransaction` SHALL be a context manager that batches multiple
  `AppStateStore.dispatch` calls.
- **STA-004**: `Command` SHALL be the protocol all undoable commands satisfy: `description`,
  `execute()`, `undo()`.
- **STA-005**: `CommandHistory` SHALL be a bounded undo/redo stack for `Command`: `push(command,
  execute=True)`, `undo()`, `redo()`, `begin/end/abort_transaction`, `transaction` (context
  manager), `subscribe(callback)`, `clear()`, `can_undo`/`can_redo`, `undo_description`/`redo_description`.
- **STA-006**: `CommandTransaction` SHALL group multiple `Command` into a single atomic unit:
  `add(command)`, `execute()` (insertion order), `undo()` (reverse insertion order).
- **STA-007**: `StateMachine` SHALL be a formal finite state machine with observable current state:
  `add_state(name, on_enter, on_exit)`, `add_transition(from, to, trigger, guard)`, `trigger(event)`,
  `can_trigger(event)`, `available_triggers()`.
- **STA-008**: `HierarchicalStateMachine` SHALL be a `StateMachine` supporting composite and history
  sub-states: `add_composite`, `add_history`, `add_parallel`, `sub_trigger`, `trigger_parallel`,
  `trigger_to`.
- **STA-009**: `Router` SHALL be a named-route navigation stack with push/pop/replace semantics:
  `register(route, scene_name)`, `add_guard(NavigationGuard)`, `on_route_change(callback)`,
  `push`/`pop`/`replace`, `current_route()`, `history()`, `can_pop()`, `scene_for(route)`.
- **STA-010**: `UndoContextManager` SHALL route undo/redo to the active named `CommandHistory`:
  `register(key, history)`, `set_active(key)`, `active`, `undo`/`redo`, `can_undo`/`can_redo`,
  `subscribe_context_change(callback)`.

## 4. Operations

- **STA-020**: `AppStateStore.dispatch(patch)` SHALL apply the patch and notify subscribers;
  `select(extractor, depends_on)` SHALL create a reactive `StateSelector` backed by `extractor`.
- **STA-021**: `CommandHistory.push(command, execute=True)` SHALL add the command and optionally
  execute it first; `undo()`/`redo()` SHALL reverse/redo the most recent operation.
- **STA-022**: `CommandHistory.transaction(description)` SHALL be a context manager wrapping
  `begin_transaction`/`end_transaction`; commands pushed while open go into the transaction.
- **STA-023**: `StateMachine.trigger(event)` SHALL fire a named trigger from the current state;
  `can_trigger(event)` SHALL return whether firing would cause a transition.
- **STA-024**: `Router.push(route, params, app)` SHALL navigate to the route and append to history;
  `pop()` SHALL navigate back one entry; `replace()` SHALL replace the current history entry.
- **STA-025**: `HierarchicalStateMachine.add_history` SHALL register a composite state whose last
  sub-state is remembered and restored on re-entry.
- **STA-026**: `UndoContextManager.set_active(key)` SHALL activate the stack identified by `key`;
  `undo`/`redo` SHALL route to the active stack.

## 5. Invariants

- **STA-040**: `CommandHistory` SHALL be bounded (no unbounded memory growth); undo/redo SHALL be
  O(1) per operation.
- **STA-041**: `CommandTransaction.undo()` SHALL undo commands in reverse insertion order (correct
  atomic rollback).
- **STA-042**: `StateMachine` transitions SHALL respect guards (a transition fires only when its
  guard returns true).
- **STA-043**: `HierarchicalStateMachine` history states SHALL remember the last sub-state and
  restore it on re-entry.
- **STA-044**: `Router` navigation SHALL respect `NavigationGuard`s (a guard can veto navigation).
- **STA-045**: `StateTransaction` SHALL batch dispatches so subscribers see one consistent update,
  not partial updates.
- **STA-046**: `UndoContextManager` SHALL route undo/redo to the active named `CommandHistory`
  (multiple stacks coexist, e.g. per document or scene).

## 6. Relationships

- **STA-050**: `state` SHALL depend on `data` (`ObservableValue`) and reference `app`
  (`GuiApplication`, scenes) for `Router`. It SHALL NOT import the repository-root consumer
  `features/` package.
- **STA-051**: Consumed by `app` (`AppStateStore`, `Router`, `CommandHistory`), `features`
  (state-driven features), and `controls` (state binding).
- **STA-052**: `state` provides application state management, undo/redo, state machines, and
  navigation that the app and features consume.

## 7. Development Notes

- `AppStateStore` uses patches (`StatePatch`); confirm patch semantics (merge vs replace) and whether
  nested patches are supported.
- `Router.push` takes an `app` parameter; confirm the coupling between `Router` and `GuiApplication`
  (the router drives scene switching).
- `CommandHistory` is "bounded" — confirm the bound (max size) and eviction behaviour (oldest
  dropped? undo disabled?).
- `HierarchicalStateMachine.add_parallel` (parallel regions) — confirm whether parallel regions are
  fully supported or only declared.
- `UndoContextManager` vs `CommandHistory` — confirm multiple named stacks are intended (e.g. one per
  document or scene) and how the active context is chosen.