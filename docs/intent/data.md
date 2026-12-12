# Data — System Intent

| | |
| --- | --- |
| Package | `gui_do/data/` |
| Tier | 1 (core infrastructure) |
| Claim prefix | `DATA` |
| Status | `core` |
| Contracts | `docs/runtime_operating_contracts.md` §2 (determinism/replay), `docs/public_api_spec.md` (data-tier exports) |

## 1. Purpose

The data system owns **reactive state**: observable values, collections, streams, and
the bridges that connect model state to controls and back. Its intent is to let
consumers express "when X changes, update Y" without manual polling, and to keep model
state view-independent so the same state can drive multiple controls and scenes.

It also provides the data-side services controls need: lazy item sources for
virtualized lists, selection state, caching, dirty-region tracking, list diffing,
object pooling, async load lifecycles, and value validation.

## 2. Scope & Boundaries

**In scope:**

- Observable primitives: `ObservableValue`, `ObservableList`, `ObservableDict`,
  `ObservableStream`, `ComputedValue`.
- Model↔control bridges: `Binding`, `BindingGroup`, `PresentationModel`.
- Selection state: `SelectionModel` with `SINGLE`/`MULTI`/`RANGE` modes.
- Lazy item contracts: `VirtualItemSource`, `FixedItemSource`, `SortFilterProxySource`,
  `CollectionView`.
- Data services: `DataCache`, `InvalidationTracker`, `ListDiffCalculator`, `ObjectPool`,
  `AsyncDataProvider`/`LoadState`.
- Validation: `Validator` family, `ValidationPipeline`, `ValidationResult`.

**Out of scope (owned elsewhere):**

- Control rendering and interaction → `controls/` (`CTL`).
- Form schemas and form-level validation orchestration → `forms/` (`FRM`).
- App-level state machines and routing → `state/` (`STA`).
- Scheduling of async work → `scheduling/` (`SCH`); data only *consumes* it.

## 3. Core Abstractions

- **DATA-001**: `ObservableValue` SHALL be the minimal observable cell: get/set a value,
  subscribe/unsubscribe observers, and support silent updates and forced notification.
- **DATA-002**: `ObservableList` and `ObservableDict` SHALL be mutable collections that
  emit structured change events (`ChangeKind`) for every structural mutation.
- **DATA-003**: `ObservableStream` SHALL be a composable, lazy reactive stream with
  functional operators (`map`, `filter`, `distinct_until_changed`, `debounce`,
  `throttle`, `merge`, `zip`, `take_until`, `take`, `pairwise`).
- **DATA-004**: `ComputedValue` SHALL be a read-only value derived from one or more
  observable dependencies, with automatic dependency registration.
- **DATA-005**: `PresentationModel` SHALL be the base for view-independent presentation
  state containers that bind observables and dispose cleanly.
- **DATA-006**: `Binding` and `BindingGroup` SHALL be the reactive bridge between an
  `ObservableValue` and a target control attribute, groupable for bulk disposal.
- **DATA-007**: `SelectionModel` SHALL be observable selection state for list/grid/tree
  controls, governed by `SelectionMode` (`SINGLE`, `MULTI`, `RANGE`).
- **DATA-008**: `VirtualItemSource` SHALL be the protocol for lazy/on-demand item data
  sources; `FixedItemSource` (list-backed) and `SortFilterProxySource` (decorator with
  reactive sort/filter) SHALL implement it.
- **DATA-009**: `CollectionView` SHALL be a materialized collection pipeline
  (source → filter → sort → projector) for list/tree/grid consumers.
- **DATA-010**: `DataCache` SHALL be a typed LRU cache with bounded size and optional TTL.
- **DATA-011**: `InvalidationTracker` SHALL track dirty regions for redraw, with a
  conservative full-redraw fallback.
- **DATA-012**: `ListDiffCalculator` SHALL compute minimal-edit diffs between two lists.
- **DATA-013**: `ObjectPool` SHALL be a typed, thread-safe object recycler.
- **DATA-014**: `AsyncDataProvider` SHALL be an observable lifecycle wrapper around a
  `TaskScheduler` task, exposing an immutable `LoadState` snapshot.
- **DATA-015**: The `Validator` family (`RequiredValidator`, `RangeValidator`,
  `LengthValidator`, `PatternValidator`, `CustomValidator`, `DependentValidator`) and
  `ValidationPipeline` SHALL provide composable value validation.

## 4. Operations

### Notification and lifecycle

- **DATA-020**: Value-change notifications SHALL be delivered to all active observers
  after the mutation has been fully applied.
- **DATA-021**: `set_silently(...)` SHALL update the stored value without notifying
  observers; `force_notify()` SHALL notify observers even when the value is unchanged.
- **DATA-022**: Batch collection operations (`extend_batched`, `batch_replace`,
  `set_all`, `clear`) SHALL emit bounded change notifications — one event per batch
  operation — not one event per item.
- **DATA-023**: Stream operators SHALL NOT compute or subscribe to the source until the
  stream is subscribed; unsubscribing SHALL release upstream subscriptions.
- **DATA-024**: `ComputedValue.value` SHALL recompute only when a dependency has changed
  since the last computation; `dispose()` SHALL remove all dependency subscriptions and
  observers.
- **DATA-025**: `Binding.dispose()` SHALL stop all change propagation and restore the
  control's previous callbacks; `sync_to_control()` SHALL force an immediate
  model → control synchronisation.
- **DATA-026**: `BindingGroup.dispose()` SHALL dispose every registered binding.

### Selection

- **DATA-027**: `SelectionModel` operations SHALL respect mode: `select(...)` in
  `SINGLE` mode SHALL clear all other selections; `toggle(...)` SHALL apply in
  `MULTI`/`RANGE` modes; `set_item_count(...)` SHALL prune out-of-range selections.

### Caching, invalidation, diffing, pooling

- **DATA-028**: `DataCache.get(...)` SHALL return `None` on miss or expiry;
  `get_or_load(...)` SHALL compute via the loader on miss; `invalidate(...)` and
  `invalidate_all(...)` SHALL remove entries; expired entries SHALL never be returned.
- **DATA-029**: `InvalidationTracker.begin_frame()` SHALL return
  `(is_full_redraw, dirty_rects)` and `end_frame()` SHALL clear per-frame dirty state;
  `merge_dirty_rects()` SHALL union overlapping rects; a dirty rect covering the whole
  screen SHALL promote to full redraw.
- **DATA-030**: `ListDiffCalculator.apply_to_list(...)` SHALL make the target list match
  the new list in place.
- **DATA-031**: `ObjectPool.acquire()` SHALL return a recycled or freshly created
  instance; `release(...)` SHALL return the object for reuse; `clear()` SHALL discard
  pooled objects; the configured `max_size` SHALL be respected.

### Async loading

- **DATA-032**: `AsyncDataProvider.load(...)` SHALL schedule the fetch on the task
  scheduler and transition to `LOADING`; `cancel()` SHALL return to `IDLE`; `reset()`
  SHALL reset to `IDLE` without firing listeners; `update()` SHALL poll the scheduler for
  completion or failure.

### Validation

- **DATA-033**: `ValidationPipeline.validate(...)` SHALL run every validator in order and
  return a `ValidationResult` (passed, or failed with messages); `is_valid(...)` SHALL
  return `True` iff all validators pass; `DependentValidator` SHALL receive cross-field
  context when provided.

## 5. Invariants

- **DATA-040**: Observers SHALL be notified only after a mutation is complete; partial
  mutation states SHALL never be observable.
- **DATA-041**: Unsubscribe callables SHALL be idempotent — calling one twice SHALL be a
  no-op.
- **DATA-042**: `dispose()` on any data object that creates subscriptions SHALL release
  all of them; no orphan subscriptions SHALL survive disposal.
- **DATA-043**: Lazy pipelines (streams, computed values, collection views) SHALL NOT do
  work unless subscribed or explicitly refreshed/queried.

## 6. Relationships

- **DATA-050**: `AsyncDataProvider` SHALL depend on `scheduling/TaskScheduler`; the data
  subsystem SHALL NOT import from `controls/`, `app/`, or `features/`.
- **DATA-051**: Consumed by `controls` (data controls: list/tree/grid), `features`
  (data-driven runtime), `forms` (validation pipeline), and `app` (state replay).

## 7. Development Notes

- `CollectionView` and `SortFilterProxySource` overlap in function (filter/sort
  pipelines). Intent: `CollectionView` is the materialized consumer-facing pipeline;
  `SortFilterProxySource` is the virtualization-facing decorator over a
  `VirtualItemSource`.
- `DataCache`'s "reactive signals" (invalidation callbacks) are an implementation
  detail; the contract is the miss/expiry behavior in DATA-028.
- `StagedTaskQueue` lives in `scheduling/`, not here.