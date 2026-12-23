# App — System Intent

| | |
| --- | --- |
| Package | `gui_do/app/` |
| Tier | 9 (app and runtime) |
| Claim prefix | `APP` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §1–§6, `docs/public_api_spec.md` |

## 1. Purpose

The app system is the **runtime coordinator**: it owns the scene graph container (`Scene`), the
main loop (`UiEngine`), the frame renderer (`Renderer`), and `GuiApplication` — the single object
that wires scenes, input, capture, rendering, window management, features, workspaces, and
telemetry together. It is the integration point where every other subsystem meets.

## 2. Scope & Boundaries

**In scope:**

- `GuiApplication` (runtime coordinator), `Scene` (scene graph container), `UiEngine` (main loop),
  `Renderer` (frame renderer).
- Service container: `ServiceKey`, `ServiceScope`, `ScopeStack`.
- First-frame profiling: `FirstFrameProfiler`.
- Screen lifecycle and fallthrough chaining, pointer/cursor management, window layout/tiling,
  workspace capture/restore, feature registry, node lookup.

**Out of scope (owned elsewhere):**

- Concrete controls → `controls/` (`CTL`). Overlay popup UI → `overlays/` (`OVL`).
- Feature implementations → `features/` (`FEAT`). Event normalization → `events/` (`EVT`).
- Persistence formats → `persistence/` (`PRS`).

## 3. Core Abstractions

- **APP-001**: `GuiApplication` SHALL be the application runtime coordinator for scene, input,
  capture, and rendering.
- **APP-002**: `GuiApplication` SHALL manage scenes: `create_scene(name, pretty_name)`,
  `switch_scene(name)`, `remove_scene(name)`, `has_scene(name)`, `scene_names()`,
  `active_scene_name()`.
- **APP-003**: `GuiApplication` SHALL expose ONE public run entrypoint, `run(target_fps, ...)`,
  where `target_fps` defaults to the detected monitor refresh rate (60 fallback) unless an
  explicit value is passed; it owns final-layer exception handling and pygame cleanup and
  delegates the frame loop to a private `_run_loop(target_fps, max_frames)` over `UiEngine`;
  alongside it `update(dt_seconds)`, `shutdown()`, `quit()`.
- **APP-004**: `GuiApplication` SHALL process events: `process_event(event)` (normalize + scene
  dispatch) and `process_events(events)` (batch, returns consumed count); screen lifecycle via
  `set_screen_lifecycle`, `chain_screen_lifecycle`, `chain_screen_fallthrough`.
- **APP-005**: `GuiApplication` SHALL manage window layout/tiling: `set_window_layout_enabled`,
  `set_window_tiling_enabled`, `configure_window_tiling`, `raise_window`,
  `tile_windows`.
- **APP-006**: `GuiApplication` SHALL manage pointer/cursor: logical pointer position,
  `sync_pointer_to_logical_position`, `register_cursor`/`set_cursor`/`get_active_cursor`.
- **APP-007**: `GuiApplication.draw()` SHALL render one frame and return a list of dirty rects (or
  `None` for a full-screen redraw).
- **APP-008**: `GuiApplication` SHALL manage features: `register_feature`/`unregister_feature`/
  `get_feature`/`feature_names`, `send_feature_message(sender, target, message)`,
  `register_feature_runnable`/`run_feature_runnable`, `build_features`/`bind_features_runtime`.
- **APP-009**: `GuiApplication` SHALL support workspace capture/restore/save/load via a registered
  `workspace_manager` (`WorkspacePersistence`).
- **APP-010**: `Scene` SHALL be the top-level scene graph container: `add`/`remove`, `update(dt)`,
  `find`/`find_all` (BFS), `contains`, `node_count`, `active_window`, `top_window_at`,
  `dispatch(event, app, theme)`, `draw`.
- **APP-011**: `UiEngine` SHALL be the main loop runner for `GuiApplication`: `run(max_frames)` runs
  until `app.running` is false or an optional frame limit; `current_fps()`.
- **APP-012**: `Renderer` SHALL draw one scene with one color theme: `render(surface, scene, theme, app)`.
- **APP-013**: `ServiceScope` SHALL be a dict-backed service registry with optional parent
  inheritance: `bind(key, instance, owned)`, `get`/`get_optional`, `child`, `dispose` (LIFO).
  `ServiceKey` SHALL be a typed key; `ScopeStack` SHALL be a push/pop scope hierarchy with
  context-manager support.
- **APP-014**: `FirstFrameProfiler` SHALL collect one-time first-open hotspot timings with
  lightweight logging (`record_once`, `time_once`, `profile_first_frame`).
- **APP-015**: `FrameQualityGovernor` SHALL measure update+draw frame cost and select an
  animation-quality level (`full`, `balanced`, `low`) with spike detection, cooldowns,
  and a raise hold; `GuiApplication.configure_animation_quality`,
  `animation_quality`, and `note_frame_cost` SHALL expose/feed that governor.

## 4. Operations

- **APP-020**: `create_scene(...)` SHALL register a scene; `switch_scene(...)` SHALL make it active;
  `remove_scene(...)` SHALL remove a non-active scene and shut down its scheduler.
- **APP-021**: `add(node, scene_name)` SHALL add a root node to the application scene.
- **APP-022**: `process_event(event)` SHALL process one event through normalization and scene
  dispatch; `process_events(events)` SHALL process a batch and return the consumed count.
- **APP-023**: `set_screen_lifecycle(preamble, event_handler, postamble)` SHALL register screen
  lifecycle callbacks; `chain_screen_lifecycle(...)` SHALL compose without replacing;
  `chain_screen_fallthrough(...)` SHALL register a handler that fires only when the full pipeline
  returns unconsumed.
- **APP-024**: `set_lock_point(locking_object, point)` / `set_lock_area(lock_rect)` SHALL constrain
  pointer/lock behavior; `convert_to_window(point, window)` and `get_lock_point_motion_delta(event)`
  SHALL convert/query.
- **APP-025**: `draw()` SHALL render one frame and return dirty rects (or `None` for full-screen).
- **APP-026**: `tile_windows(...)` SHALL tile windows; `raise_window` SHALL reorder z-order.
- **APP-027**: `capture_workspace`/`restore_workspace`/`save_workspace`/`load_workspace` SHALL
  coordinate workspace state through `workspace_manager`.
- **APP-028**: `find(control_id, scene_name)` SHALL find the first node with that `control_id`;
  `find_all(predicate)` SHALL find all matching; `focus_on(control_id)` SHALL focus the first
  focusable node.
- **APP-029**: `register_feature(feature, host)` SHALL register a Feature; `send_feature_message(...)`
  SHALL send a dict message between features; `build_features(host)`/`bind_features_runtime(host)`
  SHALL invoke feature lifecycle hooks.
- **APP-030**: `Scene.dispatch(event, app, theme)` SHALL dispatch into the scene graph
  (capture/target/bubble); `Scene.top_window_at(pos)`/`top_focus_target_at(pos)`/
  `pointer_context_at(pos)` SHALL resolve pointer context.
- **APP-031**: `ServiceScope.bind(key, instance, owned=True)` SHALL register; `get` SHALL raise
  `KeyError` if missing, `get_optional` SHALL return `None`; `dispose` SHALL dispose owned
  instances in LIFO order.
- **APP-032**: `UiEngine.run(max_frames)` SHALL run until `app.running` is false or the frame limit
  is reached.
- **APP-033**: `GuiApplication.close_window_for_layout_drain(window)` SHALL offer the
  window to each registered presentation's layout-drain closer and SHALL return `True`
  only when one accepts and hides it.
- **APP-034**: `GuiApplication.configure_window_tiling(...)` SHALL configure tiling gap,
  padding, task-panel avoidance, and automatic-drain behavior; it SHALL delegate to the
  active scene's `WindowLayoutHandler`.
- **APP-035**: RETIRED — window titlebar middle-click snapping was removed. Middle-button
  presses are reserved for the command-palette action (see `FEAT-028`). The top-snap action
  is gone with the row layout (see `docs/row_layout.md`), and double-click window activation
  was retired too (see CTL-167): window activation is a single click.

## 5. Invariants

- **APP-040**: `run` SHALL have final-layer exception handling and pygame cleanup (the app SHALL
  NOT leak pygame state on crash), and SHALL return a non-zero exit code when the loop fails.
- **APP-041**: `remove_scene(...)` SHALL shut down the scene's scheduler (no orphaned schedulers).
- **APP-042**: `draw()` SHALL return dirty rects for partial redraw, or `None` for full-screen.
- **APP-043**: `Scene.find`/`find_all` SHALL use BFS order (deterministic).
- **APP-047**: Event dispatch SHALL respect **effective** visibility (the node's own flag and
  every ancestor's), and only a task panel that is effectively interactive and is *not* window
  content may block the pointer — a hidden window's widgets or a task panel used as page content
  SHALL NOT consume events meant for a visible window.
- **APP-044**: `ServiceScope.dispose` SHALL dispose owned instances in LIFO order.
- **APP-045**: `chain_screen_fallthrough` handlers SHALL fire only when the full event pipeline
  returns unconsumed (last-resort handlers).
- **APP-046**: `UiEngine.run(...)` SHALL feed the measured update+draw cost to
  `GuiApplication.note_frame_cost` after each frame when that hook exists.

## 6. Relationships

- **APP-050**: `app` is the top orchestrator and SHALL depend on `events`, `data`, `scheduling`,
  `graphics`, `layout`, `theme`, `focus`, `actions`, `controls`, `overlays`, `features`,
  `persistence`, and `telemetry`. It SHALL NOT import the repository-root consumer `features/`
  package (boundary contract).
- **APP-051**: Consumed by the repository-root `features/` package (consumer code) and
  `gui_do_demo.py` (entrypoint).
- **APP-052**: `app` is the integration point that wires all subsystems together.

## 7. Development Notes

- `GuiApplication` is a large coordinator (scene, input, cursor, window, feature, workspace,
  telemetry in one class). Consider splitting into services; `ServiceScope` already exists — verify
  whether it is actually used or whether `GuiApplication` uses direct attribute wiring.
- The window layout/tiling methods on `GuiApplication` overlap `WindowLayoutHandler` in
  `layout/`: the app orchestrates tiling/drain and owns the presentation closer, while
  `layout/` computes the geometry and focus policy. Keep that split explicit when adding
  window behavior.
- Resolved: `lower_window` was removed from `GuiApplication` (APP-005/APP-026 amended) when the
  window UX changed from overlapping z-order to non-overlapping tiling that scales windows to
  fit the work area (LAY-012, LAY-018/LAY-019, LAY-030, LAY-046). Demotion is modeled
  internally by `WindowLayoutHandler` (`demoted_windows`); there is no public demotion
  entry point.
- `FrameQualityGovernor` is process-wide animation-quality policy fed by `UiEngine` and
  consumed by window rendering; it deliberately changes quality only during animations,
  not the settled draw path.
- Resolved: `run` is the only public loop entry point, and `_run_loop` is its private frame loop;
  callers no longer choose between two entry names.
- `FirstFrameProfiler` is performance instrumentation; confirm it is opt-in and not enabled by
  default.
- `ErrorContext`, `_SceneRuntime`, `_ScreenLifecycleEntry`, `_FallthroughEntry` are internal
  helpers; their contracts are not pinned here.