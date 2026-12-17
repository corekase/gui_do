# Features — System Intent

| | |
| --- | --- |
| Package | `gui_do/features/` |
| Tier | 9 (app and runtime) |
| Claim prefix | `FEAT` |
| Status | `core` |
| Contracts | `docs/architecture.md` (tier placement), `docs/runtime_operating_contracts.md` §1–§6, `docs/demo_feature_layout.md` |

## 1. Purpose

The features system is the **composition system**: it lets consumers build GUIs as managed *feature*
units that the host (`GuiApplication`) registers, builds, binds, runs, and shuts down. Each feature
owns a slice of behaviour (a window, a panel, domain logic, a workflow) and composes with others
through messages and declarative specs. This is how `features/` and any consumer assembles the
application — features are the unit of reuse.

## 2. Scope & Boundaries

**In scope:**

- Feature lifecycle: `Feature` (base), `DirectFeature`, `LogicFeature`, `RoutedFeature`.
- Messaging: `FeatureMessage`, logic bindings, queued-message routing.
- Declarative specs: `FeatureSpec` and companion specs (`WindowSpec`, `RuntimeSceneSpec`,
  `ActionSpec`, `SceneRootSpec`, `TaskPanelButtonSpec`, `MenuStripSpec`, ...).
- Scene/window provisioning: `SceneSetupSpec`, `ScenePresentationModel`, `FeatureWindowBinding`.
- Control placement: `ControlPlacementSpec`, `ControlRegistry`, `TabPanelManager`.
- Orchestration specs: `FeatureDependencySpec`, `WorkflowSpec`, `RecomputeNodeSpec`,
  `QoSPolicySpec`, `HealthProbeSpec`, `WorkloadBudgetSpec`, `CheckpointSpec`.
- Runtime facilities: `FeatureRuntimeScope`, `FeatureOperationContext`, `FeatureOperationBus`.

**Out of scope (owned elsewhere):**

- Host application → `app/` (`APP`). Concrete controls → `controls/` (`CTL`).
- Event bus → `events/` (`EVT`). Feature implementations live in consumer code (`features/`).

## 3. Core Abstractions

- **FEAT-001**: `Feature` SHALL be the base unit for managed GUI lifecycle composition, with
  lifecycle hooks: `on_register(host)`, `on_unregister(host)`, `build(host)`, `bind_runtime(host)`,
  `configure_accessibility(host, tab_index_start)`, `shutdown_runtime(host)`, `handle_event(host,
  event)`, `on_update(host)`, `draw(host, surface, theme)`, `prewarm(host, surface, theme)`.
- **FEAT-002**: `Feature` SHALL support persistent state: `save_state() -> JSON-serializable dict`,
  `restore_state(state)`.
- **FEAT-003**: `Feature` SHALL support inter-feature messaging: `send_message(target_feature_name,
  message)`, `enqueue_message(FeatureMessage)`/`peek_message`/`pop_message`/`clear_messages`
  (queue), `has_messages()`/`message_count()`.
- **FEAT-004**: `Feature` SHALL support logic bindings: `bind_logic(logic_feature_name, alias)`,
  `unbind_logic`, `send_logic_message(message, alias)`, `bound_logic_name()`.
- **FEAT-005**: `Feature` SHALL support namespaced font roles: `register_font_role(host, role_name,
  size, ...)`, `register_font_roles(...)`, `use_font_roles(role_names)`, `font_role(role_name)`.
- **FEAT-006**: `Feature` SHALL validate host requirements: `host_requirements_for(hook_name) ->
  required host field names`, `validate_host_for(host, hook_name)`.
- **FEAT-007**: `DirectFeature` SHALL be a `Feature` subtype for direct screen
  event/update/draw integration: `handle_direct_event`, `on_direct_update(dt_seconds)`,
  `draw_direct(surface, theme)`.
- **FEAT-008**: `LogicFeature` SHALL be a `Feature` subtype for domain logic routed through message
  commands: `on_logic_command(host, message)`, `on_update(host)`.
- **FEAT-009**: `RoutedFeature` SHALL be a `Feature` subtype that routes queued messages by a
  canonical topic key: `message_handlers()` (topic → handler), `on_message(host, message)`,
  `on_update(host)`; `bind_runtime` SHALL always require `'app'` for scheduling.
- **FEAT-010**: `FeatureMessage` SHALL be the structured message envelope used for inter-feature
  transport: `from_payload(sender, target, payload)`, `topic()`/`command()`/`event()`.
- **FEAT-011**: `FeatureSpec` SHALL be the declarative descriptor for a host-registered feature
  object, with companion specs (`WindowSpec`, `RuntimeSceneSpec`, `ActionSpec`, `SceneRootSpec`,
  `TaskPanelButtonSpec`, `TooltipBindingSpec`, `MenuStripSpec`, ...).
- **FEAT-012**: `ScenePresentationModel` SHALL own scene roots and per-scene task-panel provisioning:
  `ensure_scene_root`/`get_scene_root`/`register_scene_root`,
  `ensure_scene_task_panel`/`register_scene_task_panel`/`get_scene_task_panel`.
- **FEAT-013**: `ControlRegistry` SHALL accumulate control placement specs for a single container:
  `register(specs)`, `add_label`, `add_control`; `ControlPlacementSpec` SHALL be declarative placement
  metadata for a single control.
- **FEAT-014**: `TabPanelManager` SHALL manage the mapping of tab keys to lists of child controls:
  `register(key, controls)`, `on_activate(key, callback)`, `activate(key)`, `append_to`/`remove_from`.
- **FEAT-015**: `features` SHALL include declarative orchestration specs: `FeatureDependencySpec`,
  `WorkflowSpec`, `RecomputeNodeSpec`, `QoSPolicySpec`, `HealthProbeSpec`, `WorkloadBudgetSpec`,
  `CheckpointSpec`.
- **FEAT-016**: `FeatureWindowPresentationModel.has_window(window)` SHALL resolve a window
  by object identity, then `control_id`, then binding scan, and SHALL report registration
  independent of whether the window has a task-bar toggle.
- **FEAT-017**: `FeatureWindowPresentationModel.has_task_bar_entry(window)` SHALL be true
  only when the window is registered and its binding's configured toggle control exists
  on the host; registration alone SHALL NOT qualify a window as a task-bar window.

## 4. Operations

- **FEAT-020**: The lifecycle hook order SHALL be: `on_register` → `build` → `bind_runtime` →
  (runtime: `handle_event`/`on_update`/`draw`) → `shutdown_runtime` → `on_unregister`.
- **FEAT-021**: `Feature.send_message(target_feature_name, message)` SHALL send a `FeatureMessage` to
  another feature; `send_logic_message` SHALL send to bound logic features.
- **FEAT-022**: `Feature.save_state()`/`restore_state()` SHALL round-trip persistent state as a
  JSON-serializable dict.
- **FEAT-023**: `RoutedFeature.message_handlers()` SHALL map topic names to handlers; `on_message`
  SHALL dispatch by topic (unresolved topics ignored by default).
- **FEAT-024**: `ControlRegistry.register(specs)` SHALL place a sequence of `ControlPlacementSpec`
  entries in the container.
- **FEAT-025**: `TabPanelManager.activate(key)` SHALL show controls for `key`, hide all others, and
  fire `on_activate` callbacks.
- **FEAT-026**: `ScenePresentationModel.ensure_scene_root(scene_name, control_id)` SHALL create or get
  the scene root for a scene.
- **FEAT-027**: `FeatureWindowPresentationModel.close_for_layout_drain(window)` SHALL hide
  only a task-bar window, sync its toggle state, suppress the normal visibility re-tile,
  and return `True`; it SHALL return `False` for non-task-bar windows.
- **FEAT-028**: The command-palette action bind SHALL show the palette when it is closed;
  when it is open, a middle-button press outside the palette panel SHALL hide it, while a
  press inside the panel SHALL activate the entry under the pointer.

## 5. Invariants

- **FEAT-040**: Features SHALL be composable units that the host (`GuiApplication`) registers and
  unregisters; a feature SHALL NOT own the host.
- **FEAT-041**: `FeatureMessage` SHALL be the single envelope for inter-feature transport (structured:
  topic/command/event).
- **FEAT-042**: `Feature` state (`save_state`/`restore_state`) SHALL be JSON-serializable (no
  non-serializable state persisted).
- **FEAT-043**: `RoutedFeature.bind_runtime` SHALL require `'app'` (for scheduling); host
  requirements are enforced via `host_requirements_for`/`validate_host_for`.
- **FEAT-044**: `Feature` font roles SHALL be namespaced (owned by the feature) and bound to global
  roles via `use_font_roles`.
- **FEAT-045**: `Feature` lifecycle hooks SHALL declare their required host fields via
  `host_requirements_for`, and the host SHALL be validated before the hook runs.
- **FEAT-046**: A user-driven window open (task bar button, window menu, command palette) SHALL apply
  the top-snap focus action once the window's visibility transition has completed; startup
  visibility syncs and re-shows of an already-visible window SHALL NOT move it.
- **FEAT-047**: A user-driven window close SHALL preserve the top-snap row: the window that owns the
  top row (the user's main window) SHALL stay there at full size while the remaining windows re-solve
  below it.
- **FEAT-048**: Window placement SHALL follow the windows' spatial relations, not their z-order: a
  window clearly above or left of another SHALL keep that relation across every solve, and a control
  dragged onto a pane edge SHALL count as a move towards that edge.

## 6. Relationships

- **FEAT-050**: `features` SHALL depend on `app` (host), `controls`, `overlays`, `actions`, `theme`,
  `state`, `persistence`, `telemetry`, and `accessibility`. It SHALL NOT import the repository-root
  consumer `features/` package (consumer code defines feature implementations; `gui_do/features` is
  the framework side).
- **FEAT-051**: Consumed by the repository-root `features/` package (consumer code) and `app`
  (`GuiApplication` registers features).
- **FEAT-052**: `features` is the composition system that lets consumers build GUIs as managed
  feature units.

## 7. Development Notes

- Task-bar membership is deliberately narrower than window registration: a window can be
  registered for lifecycle and still be excluded from window-menu/task-panel lists and
  automatic drain. Preserve that distinction when adding a window type.
- `features` is the largest subsystem (153 classes, 22 modules). Much of it is declarative specs
  (`data_driven_runtime` has 57 classes, `runtime_systems` has 56). Confirm which specs are core vs
  speculative/aspirational.
- The `runtime_systems` specs (`WorkflowSpec`, `QoSPolicySpec`, `HealthProbeSpec`, `CheckpointSpec`,
  `WorkloadBudgetSpec`, `RecomputeNodeSpec`) look like advanced orchestration / QoS / recovery
  systems. Confirm whether these are implemented or only declared — this is exactly the "intent"
  question: are these the intended future systems the docs should pin down?
- The `Feature` lifecycle (`on_register`/`build`/`bind_runtime`/`shutdown_runtime`/`on_unregister`)
  is the core; the many `runtime_*_helpers`/`*_builders`/`*_factories` modules are implementation
  helpers.
- `FeatureMessage` + logic bindings + `RoutedFeature` topic routing is the messaging system; confirm
  it is distinct from `events/EventBus` (feature-to-feature vs control-to-control).
- Font roles (`register_font_role`/`use_font_roles`) couple features to the theme/font system;
  confirm the namespacing scheme.
- `SceneSetupSpec`/`ScenePresentationModel`/`FeatureWindowBinding` are described as "for demo or app
  hosts"; clarify whether `features` is demo-oriented or general-purpose.