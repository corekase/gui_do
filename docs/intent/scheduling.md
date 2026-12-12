# Scheduling — System Intent

| | |
| --- | --- |
| Package | `gui_do/scheduling/` |
| Tier | 1 (core infrastructure) |
| Claim prefix | `SCH` |
| Status | `core` |
| Contracts | `docs/runtime_operating_contracts.md` §1–§4 (guarantees, budgets, determinism) |

## 1. Purpose

The scheduling system owns **time and deferred work**: timers, tweens, animation
sequencing, cooperative coroutines, threaded background tasks, rate limiters, and
scene timelines. Its intent is to give the runtime a small set of frame-driven,
cancellable, budget-bounded executors so that "do X after/over/while Y" is expressed
declaratively rather than with ad-hoc `pygame.time` polling.

Two execution models coexist by design:

- **Threaded** (`TaskScheduler`): off-UI-thread I/O and compute, with frame-safe result
  dispatch.
- **Cooperative** (`CooperativeScheduler`, coroutines, timelines, tweens): work woven
  into the frame loop, advanced by explicit `dt`.

## 2. Scope & Boundaries

**In scope:**

- Threaded task execution: `TaskScheduler`, queue limits, suspend/resume, message
  dispatch bounds, `recommended_worker_count`.
- Frame-driven timers: `Timers` (repeating and one-shot).
- Property interpolation: `TweenManager`, `TweenHandle`, `Easing`.
- Animation composition: `AnimationSequence`, `AnimationHandle`,
  `AnimationStateMachine`, `AnimationTransitionMode`.
- Control state-change animation: `TransitionManager`, `TransitionSpec`,
  `TransitionEvent`.
- Cooperative coroutines: `CooperativeScheduler`, `CoroutineHandle`, yieldables
  (`Pause`, `Sleep`, `WaitForEvent`, `WaitForSignal`, `WaitUntil`, `WaitForAll`).
- Cancellable pipelines: `DataflowPipeline`, `PipelineStage`, `PipelineHandle`,
  `CancellationToken`, `CancelledError`.
- Rate limiting: `Debouncer`, `Throttler`.
- Scene choreography: `SceneTimeline`.
- Bounded task staging: `StagedTaskQueue`.

**Out of scope (owned elsewhere):**

- The frame loop that calls `update(dt)` → `app/` (`APP`).
- Event sources that coroutines wait on → `events/` (`EVT`).
- What to do with a completed task's result → consumer (`features/`, `data/`).

## 3. Core Abstractions

- **SCH-001**: `TaskScheduler` SHALL be a threaded task runner with queue limits,
  suspend/resume, and frame-safe result dispatch.
- **SCH-002**: `Timers` SHALL be a frame-driven service for repeating and one-shot
  timers.
- **SCH-003**: `TweenManager` SHALL be the frame-driven property-interpolation core, one
  instance per scene, with `TweenHandle` for cancellation/progress and `Easing` for
  interpolation curves.
- **SCH-004**: `AnimationSequence` SHALL compose chains of sequential and parallel tween
  steps plus waits, producing an `AnimationHandle`.
- **SCH-005**: `AnimationStateMachine` SHALL map named states to `AnimationSequence`
  builders with a configurable `AnimationTransitionMode` per transition.
- **SCH-006**: `TransitionManager`/`TransitionSpec`/`TransitionEvent` SHALL animate
  control state-change events (`SHOW`, `HIDE`, `ENABLE`, `DISABLE`).
- **SCH-007**: `CooperativeScheduler` SHALL be a frame-driven cooperative coroutine
  scheduler with `CoroutineHandle` and the yieldables listed above.
- **SCH-008**: `DataflowPipeline`/`PipelineStage`/`PipelineHandle`, with
  `CancellationToken`/`CancelledError`, SHALL provide a cancellable sequential transform
  pipeline.
- **SCH-009**: `Debouncer` and `Throttler` SHALL be input-rate-limiting primitives.
- **SCH-010**: `SceneTimeline` SHALL be a frame-driven scene choreography timeline with
  time points, labels, and seek.
- **SCH-011**: `StagedTaskQueue` SHALL stage tasks for bounded draining.

## 4. Operations

### Threaded tasks

- **SCH-020**: `TaskScheduler` SHALL deliver task results, completion events, and
  failures on the UI thread via `update()`; worker threads SHALL NOT touch UI state.
- **SCH-021**: `TaskScheduler` SHALL support per-task and global suspend/resume;
  suspended tasks SHALL NOT execute or dispatch messages.
- **SCH-022**: Task message dispatch SHALL enforce configured bounds — per-task max
  queued messages, per-update dispatch limit, and dispatch time budget — so work is
  bounded, never unbounded growth.
- **SCH-023**: `TaskScheduler.recommended_worker_count(...)` SHALL return a worker count
  that reserves capacity for the UI loop.

### Timers and tweens

- **SCH-024**: `Timers.update(dt)` SHALL fire due timers; `add_timer(...)` SHALL
  register a repeating timer and `add_once(...)` SHALL register a one-shot timer that
  auto-removes after firing.
- **SCH-025**: `TweenManager.tween(...)` SHALL animate `target.attr` from its current
  value to `end_value` over `duration_seconds` with easing; `tween_fn(...)` SHALL be the
  core primitive calling `fn(eased_t)` each frame until duration elapses.
- **SCH-026**: Tweens SHALL be cancellable by handle or tag; `cancel_all_for_tag(...)`
  and `cancel_all(...)` SHALL return the count cancelled; `active_count()` SHALL report
  running tweens.

### Animation and transitions

- **SCH-027**: `AnimationSequence` SHALL compose `then(...)`/`parallel(...)`/`wait(...)`
  steps; `start()` SHALL return an `AnimationHandle`; `on_done(...)` SHALL fire once when
  all steps complete.
- **SCH-028**: `AnimationHandle.cancel()` SHALL cancel remaining steps; steps already in
  flight SHALL complete naturally.
- **SCH-029**: `AnimationStateMachine.set_state(...)` SHALL transition using the
  registered sequence builder, honoring the registered `AnimationTransitionMode`;
  `on_state_changed(...)` SHALL fire after each state change; `reset()` SHALL cancel the
  current animation and clear state.
- **SCH-030**: `TransitionManager` SHALL trigger the registered `TransitionSpec` for a
  node when `on_show`/`on_hide`/`on_enable`/`on_disable` is invoked.

### Cooperative coroutines

- **SCH-031**: `CooperativeScheduler.start(...)` SHALL return a `CoroutineHandle`;
  `update(dt)` SHALL advance all coroutines; `cancel()` on a handle SHALL clean up any
  pending subscriptions; `cancel_all()` SHALL cancel every running coroutine.
- **SCH-032**: Coroutine yieldables SHALL suspend the coroutine as follows: `Sleep`
  (seconds), `WaitForEvent` (matching `EventBus` emission), `WaitForSignal` (`Signal`
  fires), `WaitUntil` (predicate true), `WaitForAll` (all listed handles complete),
  `Pause` (exactly one frame).

### Pipelines and rate limiting

- **SCH-033**: `DataflowPipeline.run(...)` SHALL execute stages sequentially and return a
  `PipelineHandle`; `handle.result()` SHALL return the output or raise the captured
  exception; a cancelled run SHALL raise `CancelledError` when a cancelled stage is
  entered.
- **SCH-034**: `Debouncer.call(...)` SHALL delay the callback until input has been idle
  for `delay_ms`; `Throttler.call(...)` SHALL allow at most one invocation per
  `interval_ms`; both SHALL be cancellable (`cancel()`) and introspectable
  (`is_pending()` / `is_locked()`).

### Timelines

- **SCH-035**: `SceneTimeline` SHALL fire callbacks registered via `at`/`after`/
  `between`/`loop_every`; `seek(t)` SHALL fire events between the old and new time;
  `label(...)` registers a named seek point; `update(dt)` SHALL advance once per frame;
  `duration()` SHALL report the total timeline duration.

## 5. Invariants

- **SCH-040**: All frame-driven schedulers SHALL be advanced by explicit `dt` from the
  frame loop (`update(dt)`); they SHALL NOT self-advance by polling the wall clock. This
  is the determinism guarantee behind `docs/runtime_operating_contracts.md`.
- **SCH-041**: Cancellation SHALL be cooperative and prompt: cancelled work SHALL stop at
  the next yield or update boundary.
- **SCH-042**: Per-frame scheduler work SHALL respect the budget contract in
  `docs/runtime_operating_contracts.md` (scheduler budget is a fraction of `dt` with a
  floor and ceiling), so scheduling never starves the frame.
- **SCH-043**: `TaskScheduler` SHALL bound total work per update; no single `update()`
  call SHALL monopolize the frame beyond configured limits.

## 6. Relationships

- **SCH-050**: `scheduling` SHALL depend on `events/` (coroutines wait on `EventBus`
  and `Signal`). It SHALL NOT import from `controls/`, `app/`, or `features/`.
- **SCH-051**: `data/AsyncDataProvider` SHALL depend on `scheduling/TaskScheduler` (the
  dependency points data → scheduling, not the reverse).
- **SCH-052**: Consumed by `app` (the update loop drives every `update(dt)`), `features`
  (task panel, animations), `controls` (tweens, transitions), and `data` (async loading).

## 7. Development Notes

- The two execution models need usage guidance: `TaskScheduler` for off-UI-thread
  I/O-bound work; `CooperativeScheduler`/timelines/tweens for frame choreography. Which
  to reach for is not yet codified as a claim.
- `StagedTaskQueue` currently lacks a docstring/contract; the intent is bounded
  per-update draining to manage task backlog (SCH-011, SCH-043).
- `Easing` is an easing registry; custom easing callables SHALL be accepted wherever an
  `Easing` value is accepted.