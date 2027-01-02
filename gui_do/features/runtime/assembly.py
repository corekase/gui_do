"""Generalized data-driven runtime and feature wiring helpers."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence, Mapping
from typing import TYPE_CHECKING, Any, cast

import pygame
from pygame import Rect

from ...controls.chrome.menu_bar_control import MenuEntry, MenuStripControl, SceneMenuOptions, WindowMenuOptions
from ...controls.chrome.window_control import WindowControl
from ...controls.data.tab_control import TabControl
from ...controls.input.button_control import ButtonControl
from ...controls.display.label_control import LabelControl
from ...layout.flex_layout import FlexLayout
from ...app.service_scope import ServiceScope
from ...app.virtual_resolution import (
    resolve_virtual_metric,
    resolve_virtual_offset,
    resolve_virtual_point,
    resolve_virtual_size,
)
from ..lifecycle.core import (
    Feature,
    FeatureWindowPresentationModel,
    SceneSetupSpec,
    WindowEffectsSpec,
    ScenePresentationModel,
    apply_scene_setup_specs,
    create_anchored_feature_window,
    resolve_scene_selection_callback,
    setup_standard_font_roles,
)
from .helpers import (
    apply_accessibility_sequence as _apply_accessibility_sequence,
    apply_runtime_scene_pristine_assets as _apply_runtime_scene_pristine_assets,
    bind_runtime_scene_exit_keys as _bind_runtime_scene_exit_keys,
)
from .models import (
    ActiveTabUpdateRouter,
    HostApplicationConfig,
    NotificationSpec,
    TabbedPresenterSpec,
    TelemetryConfig,
    build_notification_center,
)
from .facilities import FeatureOperationBus, FeatureRuntimeScope
from .effect_bindings import (
    bind_feature_event_subscription,
    bind_feature_runtime_services,
    bind_observable_effects,
    bind_signal_effects,
    bind_store_selectors,
    bind_store_subscriptions,
    create_feature_operation_bus,
    create_feature_runtime_scope,
    resolve_feature_runtime_services,
    unbind_feature_event_subscription,
)
from .scene_ui_helpers import (
    add_menu_strip_from_spec,
    add_standard_menu_strip,
    add_window_button,
    add_window_button_row,
    add_window_control,
    add_window_label,
    bind_palette_window_action_bind,
    bind_task_panel_focus_toggle,
    build_tools_menu_entries,
    centered_overlay_rect,
    create_auto_sized_styled_label,
    create_shortcut_help_overlay,
    register_action_hotkeys,
    register_control_key_bindings,
    register_global_pointer_actions,
    register_tooltip_attr_specs,
    register_tooltip_specs,
    setup_scene_command_palette_bindings,
)
from ..scene.task_panel_builder import (
    add_scene_task_panel_items,
    add_task_panel_buttons,
    add_task_panel_scene_nav_button,
    create_task_panel_slot_layout,
    ensure_scene_task_panel,
)
from .systems import (
    FeatureDependencySpec,
    ExecutionContextSpec,
    WorkloadBudgetClassSpec,
    WorkloadBudgetSpec,
    CheckpointDomainSpec,
    CheckpointSpec,
    SagaStepSpec,
    SagaSpec,
    ReactiveSourceSpec,
    ReactiveNodeSpec,
    ReactiveGraphSpec,
    MigrationStepSpec,
    MigrationTargetSpec,
    ContractMigrationSpec,
    RuntimePolicySpec,
    EffectBindingSpec,
    EventPipelineStageSpec,
    EventPipelineSpec,
    DurableOperationBindingSpec,
    DurableOperationQueueSpec,
    DurableQueueRecord,
    CapabilityProviderSpec,
    CapabilityRequirementSpec,
    ProjectionNodeSpec,
    ProjectionSpec,
    PolicyDecision,
    WorkflowStepSpec,
    WorkflowSpec,
    RecomputeNodeSpec,
    QoSPolicySpec,
    HealthProbeSpec,
    ReplaySpec,
    ReplacePolicySpec,
    WorkflowCoordinator,
    RuntimePolicyEngine,
    EffectLifetimeOrchestrator,
    EventPipelineRuntime,
    DurableOperationQueueRuntime,
    CapabilityContractRuntime,
    ProjectionRuntime,
    RecomputeOrchestrator,
    QoSPolicyRuntime,
    FeatureHealthRuntime,
    RuntimeReplayHarness,
    FeatureHotSwapManager,
    ExecutionContextRuntime,
    WorkloadBudgetBrokerRuntime,
    CheckpointRecoveryRuntime,
    SagaCompensationRuntime,
    ReactiveDependencyGraphRuntime,
    ContractMigrationRuntime,
    build_routed_runtime_systems,
)
from .registration_helpers import (
    instantiate_features_from_specs as _instantiate_features_from_specs,
    register_features_from_specs as _register_features_from_specs,
    register_window_presentation_specs as _register_window_presentation_specs,
    register_window_tab_builders as _register_window_tab_builders,
)
from .routed_helpers import (
    configure_routed_feature_runtime as _configure_routed_feature_runtime,
)
from .window_toggle_helpers import (
    add_task_panel_window_toggle_group as _add_task_panel_window_toggle_group,
    apply_window_toggle_accessibility as _apply_window_toggle_accessibility,
    collect_window_toggle_controls as _collect_window_toggle_controls,
    register_window_toggle_tooltips as _register_window_toggle_tooltips,
)
from .task_panel_helpers import (
    add_task_panel_button as _add_task_panel_button,
    add_task_panel_buttons as _add_task_panel_buttons,
)
from .tab_helpers import (
    compute_tabbed_window_layout as _compute_tabbed_window_layout,
    create_feature_presented_window as _create_feature_presented_window,
    create_presented_anchored_window as _create_presented_anchored_window,
    create_presented_window_from_spec as _create_presented_window_from_spec,
    create_tab_control_from_specs as _create_tab_control_from_specs,
    register_tab_update_handlers as _register_tab_update_handlers,
    register_window_tab_builder_specs as _register_window_tab_builder_specs,
    setup_feature_presenter_tabs as _setup_feature_presenter_tabs,
    setup_feature_presenter_tabs_from_window_content as _setup_feature_presenter_tabs_from_window_content,
)
from .spec_factories import (
    make_exit_action as _make_exit_action,
    make_palette_toggle_action as _make_palette_toggle_action,
    make_scene_nav_action as _make_scene_nav_action,
    make_static_accessibility_spec as _make_static_accessibility_spec,
    make_window_toggle_spec as _make_window_toggle_spec,
)
from .spec_builders import (
    build_action_specs as _build_action_specs,
    build_feature_specs as _build_feature_specs,
    build_feature_window_bundle_specs as _build_feature_window_bundle_specs,
    build_scene_nav_actions as _build_scene_nav_actions,
    build_static_accessibility_specs as _build_static_accessibility_specs,
    build_window_toggle_specs as _build_window_toggle_specs,
)
from .config_builders import (
    build_cursor_specs as _build_cursor_specs,
    build_font_role_specs as _build_font_role_specs,
    build_host_application_config as _build_host_application_config,
    build_runtime_scene_specs as _build_runtime_scene_specs,
    build_scene_bundle_specs as _build_scene_bundle_specs,
    build_scene_root_specs as _build_scene_root_specs,
    build_scene_setup_specs as _build_scene_setup_specs,
)
from .spec_models import (
    AccessibilitySequenceSpec,
    ActionBindingSpec,
    ActionHotkeySpec,
    ActionSpec,
    AnchoredWindowSpec,
    AutoSizedStyledLabelSpec,
    ControlKeyBindingSpec,
    CursorBindingSpec,
    CursorSpec,
    EventSubscriptionSpec,
    FailurePolicySpec,
    FeatureOperationSpec,
    FeatureSpec,
    FeatureWindowBundleBindingSpec,
    FontRoleBindingSpec,
    GlobalPointerActionSpec,
    HostApplicationBindingSpec,
    LogicBindingSpec,
    MenuStripSpec,
    ObservableEffectSpec,
    PaletteBindingSpec,
    PaletteInputBindSpec,
    PresenterButtonSpec,
    PresenterLabelSpec,
    RightAnchoredTaskPanelButtonSpec,
    RoutedFeatureLifecycleSpec,
    RoutedRuntimeSpec,
    RuntimeSceneBindingSpec,
    RuntimeSceneSpec,
    SceneBundleBindingSpec,
    SceneCommandPaletteSpec,
    SceneRootBindingSpec,
    SceneRootSpec,
    SceneSetupBindingSpec,
    SceneTaskPanelItemsResult,
    SceneTaskPanelSpec,
    ServiceBindingSpec,
    ServiceConsumerSpec,
    ShortcutOverlaySpec,
    SignalEffectSpec,
    StaticAccessibilitySpec,
    StoreSelectorSpec,
    StoreSubscriptionSpec,
    TabBuilderSpec,
    TaskPanelButtonSpec,
    TaskPanelFocusToggleSpec,
    TaskPanelSceneNavButtonSpec,
    TaskPanelSlotLayoutSpec,
    TaskPanelWindowToggleGroupSpec,
    TaskPanelWindowTogglePlacement,
    TooltipBindingSpec,
    WindowSpec,
    WindowTitlebarControlsSpec,
    WindowToggleBindingSpec,
)

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...controls.base.ui_node import UiNode
    from ...controls.chrome.window_presenter import WindowPresenter
    from ...events.event_bus import EventBus
    from ...overlays.command_palette_manager import CommandPaletteManager
    from ...overlays.shortcut_help_overlay import ShortcutHelpOverlay
    from ...overlays.tooltip_manager import TooltipManager
    from ...persistence.scene_transition_manager import SceneTransitionStyle
    from ...scheduling.task_scheduler import TaskScheduler
    from ..lifecycle.core import FeatureManager, FeatureWindowBinding, TabPanelManager


# ---------------------------------------------------------------------------
# Host application bootstrap
# ---------------------------------------------------------------------------

def bootstrap(host: object, config: HostApplicationConfig) -> None:
    """Bootstrap a host application from a declarative HostApplicationConfig.

    Sets the following attributes on *host* as side-effects:
    - screen, screen_rect, virtual_resolution, font_roles, app
    - run (delegates to app.run())
    - scene_transitions
    - scene_presentation
    - One ``{scene_name}_root`` attribute per SceneRootSpec
    - One attribute per FeatureSpec.attr_name
    - window_presentation
    - action_registry, _palette_manager
    - ``go_to_{scene_name}`` navigation helpers for every configured scene
    """
    from ...app.display import ScreenMode, create_display, resolve_session_display_size
    from ...app.gui_application import GuiApplication
    from ...app.virtual_resolution import VirtualResolution
    from ...actions.action_registry import ActionRegistry
    from ...theme.font_role_registry import FontRoleRegistry
    from ...persistence.scene_transition_manager import SceneTransitionManager, SceneTransitionStyle

    # 1 – Display. Screen setup: ``display_size=None`` auto-detects the
    # session-maximum resolution; a declared tuple is the exact size in both
    # screen modes. The ``fullscreen`` flag overrides
    # ``screen_mode`` when set (None defers to it). The resulting physical
    # geometry is what the virtual resolution is computed against.
    screen_mode = ScreenMode(config.screen_mode)
    if config.fullscreen is True:
        effective_mode = ScreenMode.FULLSCREEN
    elif config.fullscreen is False:
        effective_mode = ScreenMode.WINDOWED
    else:
        effective_mode = screen_mode
    session_size = resolve_session_display_size(
        config.display_size,
        effective_mode,
        config.windowed_size,
        fallback=config.virtual_resolution,
    )
    setattr(host, "screen", create_display(session_size, fullscreen=effective_mode is ScreenMode.FULLSCREEN))
    pygame.display.set_caption(config.window_title)
    setattr(host, "screen_rect", getattr(host, "screen").get_rect())
    # Resolution independence: map the real display onto the virtual reference
    # resolution features are authored against. No reference configured means
    # reference == display size (identity scale, today's behavior).
    setattr(
        host,
        "virtual_resolution",
        VirtualResolution.for_display(getattr(host, "screen").get_size(), config.virtual_resolution),
    )

    # 2 – Font roles
    setattr(host, "font_roles", FontRoleRegistry())
    setup_standard_font_roles(getattr(host, "font_roles"), config.fonts, *config.font_role_specs)

    # 3 – Application
    setattr(host, "app", GuiApplication(getattr(host, "screen"), font_roles=getattr(host, "font_roles"),
                                        virtual_resolution=getattr(host, "virtual_resolution")))

    # 3a – Convenience run() delegating to the application run loop.
    setattr(host, "run", lambda: getattr(host, "app").run())

    # 4 – Cursors
    default_cursor: str | None = None
    for cursor in config.cursors:
        getattr(host, "app").register_cursor(cursor.name, cursor.path, cursor.hotspot)
        if default_cursor is None:
            default_cursor = cursor.name
    if default_cursor is not None:
        getattr(host, "app").set_cursor(default_cursor)

    # 5 – Telemetry
    getattr(host, "app").configure_telemetry(
        enabled=config.telemetry.enabled,
        live_analysis_enabled=config.telemetry.live_analysis_enabled,
        file_logging_enabled=config.telemetry.file_logging_enabled,
    )

    # 6 – Layout anchor bounds
    getattr(host, "app").layout.set_anchor_bounds(getattr(host, "screen_rect"))

    # 7 – Scene transitions + scene setup
    setattr(host, "scene_transitions", SceneTransitionManager(
        getattr(host, "app"),
        default_style=SceneTransitionStyle.FADE,
        default_duration=0.5,
    ))
    apply_scene_setup_specs(getattr(host, "app"), config.scene_specs,
                            scene_transitions=getattr(host, "scene_transitions"))

    # 8 – Navigation convenience helpers (go_to_{scene_name})
    for spec in config.scene_specs:
        sn = spec.name
        setattr(host, f"go_to_{sn}", lambda _sn=sn: getattr(host, "scene_transitions").go(_sn))

    # 9 – Scene presentation model
    setattr(host, "scene_presentation", ScenePresentationModel(host))

    # 10 – Declared scene roots
    for root_spec in config.scene_roots:
        root_attr = f"{root_spec.scene_name}_root"
        setattr(
            host,
            root_attr,
            getattr(host, "scene_presentation").ensure_scene_root(
                root_spec.scene_name,
                control_id=root_spec.control_id,
                draw_background=root_spec.draw_background,
            ),
        )

    # 11 – Features, window presentation
    instantiate_features_from_specs(host, config.feature_specs)
    setattr(host, "window_presentation", FeatureWindowPresentationModel(
        host,
        tile_windows=getattr(host, "app").tile_windows,
    ))
    register_window_presentation_specs(getattr(host, "window_presentation"), config.window_specs)
    register_features_from_specs(getattr(host, "app"), host, config.feature_specs)

    # 12 – Action registry + command palette
    setattr(host, "action_registry", ActionRegistry())
    palette_spec = getattr(config, "palette_spec", None)
    setattr(host, "_palette_spec", palette_spec)
    setattr(host, "_palette_manager", None)
    wants_palette = bool(
        palette_spec is not None
        or any(str(getattr(spec, "kind", "")) == "palette_toggle" for spec in config.action_specs)
    )
    if wants_palette:
        _ensure_command_palette_manager(host, palette_requested=True)
    declare_host_actions(host, config.action_specs)

    # 13 – Build features, sync visibility, pristine assets, standard actions
    getattr(host, "app").build_features(host)
    getattr(host, "window_presentation").sync_initial_visibility()
    _apply_runtime_scene_pristine_assets(getattr(host, "app"), config.runtime_scene_specs)
    # Register window-presentation toggle handlers on the app-level action dispatcher
    # so they are callable by name (e.g. from the command palette selection path).
    if getattr(host, "app").actions is not None:
        for _name, _cb in getattr(host, "window_presentation").action_callbacks().items():
            getattr(host, "app").actions.register_action(_name, lambda _ev, _f=_cb: (_f() or True))
    _bind_runtime_scene_exit_keys(
        getattr(host, "app").actions,
        config.runtime_scene_specs,
        key=pygame.K_ESCAPE,
        action_name="exit",
    )
    getattr(host, "app").bind_features_runtime(host)

    # 14 – Accessibility metadata
    window_toggle_controls = _collect_window_toggle_controls(host, getattr(host, "window_presentation"))
    base_controls = build_host_main_tab_order(host, window_toggle_controls)
    apply_host_main_accessibility(host, base_controls, config.static_accessibility_specs)

    # 15 – Switch to initial scene
    getattr(host, "app").switch_scene(config.initial_scene_name)


def declare_host_actions(host: object, action_specs: Sequence[ActionSpec]) -> None:
    """Declare all standard actions on host.action_registry from declarative specs.

    Also binds any declared key to the application input dispatcher so the user's
    key choice (e.g. F5 for palette_toggle) is honoured without any hidden auto-binding.
    """
    r = getattr(host, "action_registry")
    app_actions = getattr(getattr(host, "app"), "actions", None)
    for spec in action_specs:
        handler = _build_standard_action_handler(host, spec)
        if spec.category is None:
            r.declare(spec.action_id, spec.label, handler)
        else:
            r.declare(spec.action_id, spec.label, handler, category=spec.category)
        if app_actions is not None:
            app_actions.register_action(str(spec.action_id), lambda _ev, _h=handler: _h(None, _ev))
        if spec.key is not None and app_actions is not None:
            app_actions.bind_key(int(spec.key), str(spec.action_id))
    getattr(host, "window_presentation").declare_actions(r, category="Windows")


def _build_standard_action_handler(host: object, spec: ActionSpec) -> Callable[[object, object], object]:
    """Return a callable action handler for a standard ActionSpec kind."""
    if spec.kind == "exit":
        def _stop(_ctx: object, _ev: object) -> object:
            setattr(getattr(host, "app"), "running", False)
            return True

        return _stop
    if spec.kind == "scene_nav":
        target = str(spec.target)

        def _navigate(_ctx: object, _ev: object) -> object:
            return getattr(host, "scene_transitions").go(target) or True

        return _navigate
    if spec.kind == "palette_toggle":
        def _toggle_palette(_ctx: object, _ev: object) -> object:
            palette_manager = _ensure_command_palette_manager(host, palette_requested=True)
            if palette_manager is None:
                return False
            if palette_manager.is_open:
                palette_manager.hide()
            else:
                palette_manager.show(getattr(host, "app"))
            return True

        return _toggle_palette
    raise ValueError(f"Unsupported action kind: {spec.kind!r}")


def _ensure_command_palette_manager(host: object, *, palette_requested: bool = False) -> CommandPaletteManager | None:
    """Return a host palette manager, creating/configuring it lazily when needed."""
    palette_manager = getattr(host, "_palette_manager", None)
    if palette_manager is not None:
        return palette_manager

    if not bool(palette_requested):
        return None

    app = getattr(host, "app", None)
    if app is None:
        return None

    from ...overlays.command_palette_manager import CommandPaletteManager

    palette_manager = CommandPaletteManager(app.overlay, app)
    setattr(host, "_palette_manager", palette_manager)

    palette_spec = getattr(host, "_palette_spec", None)
    if palette_spec is not None and bool(getattr(palette_spec, "enable_builtin_entries", False)):
        scene_transitions = getattr(host, "scene_transitions", None)
        on_scene_selected = getattr(scene_transitions, "go", None) if scene_transitions is not None else None
        window_presentation = None
        if bool(getattr(palette_spec, "connect_window_presentation", False)):
            window_presentation = getattr(host, "window_presentation", None)
        palette_manager.configure_builtin_entry_groups(
            app,
            on_scene_selected=on_scene_selected,
            window_presentation=window_presentation,
            include_scene_entries=bool(getattr(palette_spec, "include_scene_entries", True)),
            include_window_entries=bool(getattr(palette_spec, "include_window_entries", True)),
            group_order=tuple(getattr(palette_spec, "group_order", ("scenes", "windows", "custom"))),
            custom_entries_provider=getattr(palette_spec, "custom_entries_provider", None),
        )
    return palette_manager


def build_host_main_tab_order(
    host: object,
    window_toggle_controls: Sequence[tuple[FeatureWindowBinding, UiNode]],
) -> list[UiNode]:
    """Return the main-scene controls in declarative accessibility order.

    Keyboard focus order follows visual slot_index order, ensuring that tabbing
    through controls matches their visual layout in the task panel. This maintains
    accessibility best practices where focus order aligns with visual presentation.

    Args:
        host: The host application instance.
        window_toggle_controls: Sequence of (WindowSpec, control) tuples.

    Returns:
        Ordered list of controls for accessibility declaration, with windows sorted
        by their task_panel_slot_index for coherent focus flow.
    """
    base_controls: list[UiNode] = [getattr(host, "exit_button")]
    sorted_windows = sorted(
        window_toggle_controls,
        key=lambda pair: (10_000 if pair[0].task_panel_slot_index is None else int(pair[0].task_panel_slot_index)),
    )
    showcase_button = getattr(host, "showcase_button", None)

    # Keep showcase in its visual position: after the first window toggle when
    # at least one toggle exists, otherwise directly after Exit.
    if sorted_windows:
        base_controls.append(sorted_windows[0][1])
        if showcase_button is not None:
            base_controls.append(showcase_button)
        base_controls.extend(c for _b, c in sorted_windows[1:])
        return base_controls

    if showcase_button is not None:
        base_controls.append(showcase_button)
    return base_controls


def apply_host_main_accessibility(
    host: object,
    base_controls: Sequence[object],
    static_accessibility_specs: Sequence[StaticAccessibilitySpec],
) -> None:
    """Apply static and dynamic accessibility metadata after build_features."""
    for spec in static_accessibility_specs:
        control = getattr(host, spec.control_attr, None)
        if control is None:
            continue
        control.set_accessibility(role=spec.role, label=spec.label)
    apply_window_toggle_accessibility(host, getattr(host, "window_presentation"), role="toggle")








def register_companion_logic_features(
    feature_manager: FeatureManager, host: object, providers: Iterable[object]
) -> None:
    """Register companion logic features for a routed/direct feature."""
    for provider in providers:
        # Providers arrive as object from companion_providers; FeatureManager.register
        # validates the Feature instance at runtime, so this narrowing is safe.
        feature_manager.register(cast(Feature, provider), host)


def ensure_scene_scheduler(
    feature: object, host: object, *, scene_name: str = "main", attr_name: str = "scheduler"
) -> TaskScheduler:
    """Return and cache a scene scheduler on the feature instance."""
    scheduler = getattr(feature, attr_name, None)
    if scheduler is None:
        scheduler = getattr(host, "app").get_scene_scheduler(str(scene_name))
        setattr(feature, attr_name, scheduler)
    return scheduler


def apply_window_toggle_accessibility(
    host: object,
    window_presentation: FeatureWindowPresentationModel,
    *,
    role: str = "toggle",
) -> None:
    """Apply accessibility metadata for all window toggle controls declared by bindings."""
    _apply_window_toggle_accessibility(host, window_presentation, role=role)


def register_window_toggle_tooltips(
    tooltip_manager: TooltipManager, toggle_controls: Iterable[tuple[FeatureWindowBinding, UiNode]]
) -> None:
    """Register standardized window toggle tooltip labels."""
    _register_window_toggle_tooltips(tooltip_manager, toggle_controls)














































def setup_routed_runtime(feature: object, host: object, spec: RoutedRuntimeSpec) -> TaskScheduler:
    """Apply standard routed-feature runtime wiring from a declarative spec.

    Wires scheduler/logic aliases, optional action hotkeys, event subscriptions,
    and optional shortcut overlays while keeping feature bind_runtime methods short.
    """
    scheduler = configure_routed_feature_runtime(
        cast(Feature, feature),
        host,
        scene_name=str(spec.scene_name),
        scheduler_attr_name=str(spec.scheduler_attr_name),
        scheduler_dispatch_limit=spec.scheduler_dispatch_limit,
        logic_bindings=tuple(spec.logic_bindings),
    )
    runtime_scope = create_feature_runtime_scope(feature, host, spec)

    if spec.service_bindings:
        bind_feature_runtime_services(feature, host, runtime_scope, tuple(spec.service_bindings))

    operation_bus = create_feature_operation_bus(feature, host, runtime_scope, spec)

    if spec.service_consumers:
        resolve_feature_runtime_services(feature, runtime_scope, tuple(spec.service_consumers))

    if operation_bus is not None and spec.operation_service_key is not None and spec.service_consumers:
        resolve_feature_runtime_services(feature, runtime_scope, tuple(spec.service_consumers))

    if spec.store_subscriptions:
        bind_store_subscriptions(feature, runtime_scope, tuple(spec.store_subscriptions))

    if spec.store_selectors:
        bind_store_selectors(feature, runtime_scope, tuple(spec.store_selectors))

    if spec.observable_effects:
        bind_observable_effects(feature, host, runtime_scope, tuple(spec.observable_effects))

    if spec.signal_effects:
        bind_signal_effects(feature, host, runtime_scope, tuple(spec.signal_effects))

    runtime_systems = build_routed_runtime_systems(
        feature,
        host,
        runtime_scope=runtime_scope,
        operation_bus=operation_bus,
        execution_context_spec=spec.execution_context_spec,
        budget_spec=spec.budget_spec,
        checkpoint_spec=spec.checkpoint_spec,
        saga_specs=tuple(spec.saga_specs),
        reactive_graph_spec=spec.reactive_graph_spec,
        migration_spec=spec.migration_spec,
        dependency_specs=tuple(spec.feature_dependencies),
        policy_specs=tuple(spec.policy_specs),
        effect_bindings=tuple(spec.effect_bindings),
        event_pipeline_specs=tuple(spec.event_pipelines),
        durable_queue_spec=spec.durable_queue_spec,
        capability_providers=tuple(spec.capability_providers),
        capability_requirements=tuple(spec.capability_requirements),
        projection_spec=spec.projection_spec,
        workflow_specs=tuple(spec.workflow_specs),
        recompute_nodes=tuple(spec.recompute_nodes),
        qos_policies=tuple(spec.qos_policies),
        health_probes=tuple(spec.health_probes),
        replay_spec=spec.replay_spec,
    )
    if runtime_systems is not None:
        runtime_scope.own_disposable(runtime_systems)
        setattr(feature, "_routed_runtime_on_update", runtime_systems.on_update)
        runtime_scope.add_cleanup(lambda: setattr(feature, "_routed_runtime_on_update", None))
        if spec.execution_context_attr_name:
            setattr(feature, str(spec.execution_context_attr_name), runtime_systems.execution_context)
        if spec.budget_attr_name:
            setattr(feature, str(spec.budget_attr_name), runtime_systems.budget_broker)
        if spec.checkpoint_attr_name:
            setattr(feature, str(spec.checkpoint_attr_name), runtime_systems.checkpoint)
        if spec.saga_attr_name:
            setattr(feature, str(spec.saga_attr_name), runtime_systems.saga)
        if spec.reactive_graph_attr_name:
            setattr(feature, str(spec.reactive_graph_attr_name), runtime_systems.reactive_graph)
        if spec.migration_attr_name:
            setattr(feature, str(spec.migration_attr_name), runtime_systems.migration)
        if spec.policy_attr_name:
            setattr(feature, str(spec.policy_attr_name), runtime_systems.policy_engine)
        if spec.effects_attr_name:
            setattr(feature, str(spec.effects_attr_name), runtime_systems.effects)
        if spec.event_pipeline_attr_name:
            setattr(feature, str(spec.event_pipeline_attr_name), runtime_systems.event_pipelines)
        if spec.durable_queue_attr_name:
            setattr(feature, str(spec.durable_queue_attr_name), runtime_systems.durable_queue)
        if spec.capability_attr_name:
            setattr(feature, str(spec.capability_attr_name), runtime_systems.capability_contracts)
        if spec.projection_attr_name:
            setattr(feature, str(spec.projection_attr_name), runtime_systems.projection)
        if spec.workflow_attr_name:
            setattr(feature, str(spec.workflow_attr_name), runtime_systems.workflow_coordinator)
        if spec.recompute_attr_name:
            setattr(feature, str(spec.recompute_attr_name), runtime_systems.recompute)
        if spec.qos_attr_name:
            setattr(feature, str(spec.qos_attr_name), runtime_systems.qos)
        if spec.health_attr_name:
            setattr(feature, str(spec.health_attr_name), runtime_systems.health)
        if spec.replay_attr_name:
            setattr(feature, str(spec.replay_attr_name), runtime_systems.replay)

    if spec.hot_swap_attr_name:
        manager = getattr(feature, "_feature_manager", None)
        if manager is not None:
            setattr(feature, str(spec.hot_swap_attr_name), FeatureHotSwapManager(manager, host))
            runtime_scope.add_cleanup(lambda: setattr(feature, str(spec.hot_swap_attr_name), None))

    app = getattr(host, "app", None)
    app_actions = getattr(app, "actions", None)
    app_events = getattr(app, "events", None)

    if spec.action_hotkeys and app_actions is not None:
        register_action_hotkeys(app_actions, tuple(spec.action_hotkeys), feature=feature, host=host)

    if spec.global_pointer_actions and app_actions is not None:
        register_global_pointer_actions(app_actions, tuple(spec.global_pointer_actions))

    if spec.control_key_bindings and app_actions is not None:
        register_control_key_bindings(feature, app_actions, tuple(spec.control_key_bindings))

    if spec.event_subscriptions and app_events is not None:
        for subscription in spec.event_subscriptions:
            bind_feature_event_subscription(feature, app_events, subscription)

    if spec.shortcut_overlays and app is not None:
        for overlay_spec in spec.shortcut_overlays:
            action_registry = None
            if overlay_spec.action_registry_attr:
                action_registry = getattr(host, str(overlay_spec.action_registry_attr), None)
            overlay = create_shortcut_help_overlay(
                app,
                action_registry=action_registry,
                width=int(overlay_spec.width),
                height=int(overlay_spec.height),
                offset_x=int(overlay_spec.offset_x),
                offset_y=int(overlay_spec.offset_y),
                manual_shortcut_lines=tuple(overlay_spec.manual_shortcut_lines),
                manual_section_title=str(overlay_spec.manual_section_title),
                prepend_manual_shortcuts=bool(overlay_spec.prepend_manual_shortcuts),
                manual_shortcuts_only=bool(overlay_spec.manual_shortcuts_only),
                exclude_section_titles=tuple(overlay_spec.exclude_section_titles),
                exclude_entry_labels=tuple(overlay_spec.exclude_entry_labels),
            )
            setattr(feature, str(overlay_spec.attr_name), overlay)
            if overlay_spec.toggle_action_name and app_actions is not None:
                def _make_toggle(ov: ShortcutHelpOverlay) -> Callable[[object], bool]:
                    def _toggle_action(_e: object) -> bool:
                        ov.toggle()
                        return True
                    return _toggle_action
                action_name = str(overlay_spec.toggle_action_name)
                app_actions.register_action(action_name, _make_toggle(overlay))
                if overlay_spec.toggle_key is not None:
                    if bool(overlay_spec.toggle_global_key) and hasattr(app_actions, "bind_global_key"):
                        if overlay_spec.toggle_scene_name is not None:
                            app_actions.bind_global_key(
                                int(overlay_spec.toggle_key),
                                action_name,
                                scene=str(overlay_spec.toggle_scene_name),
                            )
                        else:
                            app_actions.bind_global_key(int(overlay_spec.toggle_key), action_name)
                    else:
                        if overlay_spec.toggle_scene_name is not None:
                            app_actions.bind_key(int(overlay_spec.toggle_key), action_name, scene=str(overlay_spec.toggle_scene_name))
                        else:
                            app_actions.bind_key(int(overlay_spec.toggle_key), action_name)

    # Register command palette first so task panel focus toggle can override if needed
    if spec.command_palette is not None and app is not None:
        palette_manager = _ensure_command_palette_manager(host, palette_requested=True)
        if palette_manager is not None:
            setup_scene_command_palette_bindings(app, palette_manager, spec.command_palette)

    if spec.task_panel_focus_toggles and app is not None and app_actions is not None:
        for tpft in spec.task_panel_focus_toggles:
            bind_task_panel_focus_toggle(
                app_actions,
                app,
                action_name=str(tpft.action_name),
                scene_name=str(tpft.scene_name),
                key=int(tpft.key),
            )

    return scheduler


def shutdown_routed_runtime(feature: object, host: object, spec: RoutedRuntimeSpec) -> None:
    """Unwire routed-feature runtime resources declared in RoutedRuntimeSpec."""
    app = getattr(host, "app", None)
    app_events = getattr(app, "events", None)
    if spec.event_subscriptions and app_events is not None:
        for subscription in spec.event_subscriptions:
            unbind_feature_event_subscription(feature, app_events, attr_name=subscription.attr_name)
    attr_name = str(getattr(spec, "runtime_scope_attr_name", "runtime_scope") or "")
    runtime_scope = getattr(feature, attr_name, None) if attr_name else None
    if runtime_scope is not None and hasattr(runtime_scope, "dispose"):
        runtime_scope.dispose()
    if attr_name:
        setattr(feature, attr_name, None)
    if spec.operation_bus_attr_name:
        setattr(feature, str(spec.operation_bus_attr_name), None)
    if spec.execution_context_attr_name:
        setattr(feature, str(spec.execution_context_attr_name), None)
    if spec.budget_attr_name:
        setattr(feature, str(spec.budget_attr_name), None)
    if spec.checkpoint_attr_name:
        setattr(feature, str(spec.checkpoint_attr_name), None)
    if spec.saga_attr_name:
        setattr(feature, str(spec.saga_attr_name), None)
    if spec.reactive_graph_attr_name:
        setattr(feature, str(spec.reactive_graph_attr_name), None)
    if spec.migration_attr_name:
        setattr(feature, str(spec.migration_attr_name), None)
    if spec.policy_attr_name:
        setattr(feature, str(spec.policy_attr_name), None)
    if spec.effects_attr_name:
        setattr(feature, str(spec.effects_attr_name), None)
    if spec.event_pipeline_attr_name:
        setattr(feature, str(spec.event_pipeline_attr_name), None)
    if spec.durable_queue_attr_name:
        setattr(feature, str(spec.durable_queue_attr_name), None)
    if spec.capability_attr_name:
        setattr(feature, str(spec.capability_attr_name), None)
    if spec.projection_attr_name:
        setattr(feature, str(spec.projection_attr_name), None)
    if spec.workflow_attr_name:
        setattr(feature, str(spec.workflow_attr_name), None)
    if spec.recompute_attr_name:
        setattr(feature, str(spec.recompute_attr_name), None)
    if spec.qos_attr_name:
        setattr(feature, str(spec.qos_attr_name), None)
    if spec.health_attr_name:
        setattr(feature, str(spec.health_attr_name), None)
    if spec.replay_attr_name:
        setattr(feature, str(spec.replay_attr_name), None)
    if spec.hot_swap_attr_name:
        setattr(feature, str(spec.hot_swap_attr_name), None)
    setattr(feature, "_routed_runtime_on_update", None)


def _resolve_routed_feature_runtime_spec(feature: object, host: object, lifecycle_spec: RoutedFeatureLifecycleSpec) -> RoutedRuntimeSpec:
    """Resolve routed runtime spec from a static value or dynamic factory."""
    if lifecycle_spec.runtime_spec_factory is not None:
        return lifecycle_spec.runtime_spec_factory(feature, host)
    if lifecycle_spec.runtime_spec is not None:
        return lifecycle_spec.runtime_spec
    raise ValueError("RoutedFeatureLifecycleSpec requires runtime_spec or runtime_spec_factory")


def register_routed_feature_companions(feature: object, host: object, lifecycle_spec: RoutedFeatureLifecycleSpec) -> tuple[object, ...]:
    """Register companion providers declared by RoutedFeatureLifecycleSpec.

    Entries in ``companion_providers`` can be either provider instances or
    zero-argument factories.
    """
    manager = getattr(feature, "_feature_manager", None)
    if manager is None:
        return ()
    providers: list[object] = []
    for provider_entry in lifecycle_spec.companion_providers:
        provider = provider_entry() if callable(provider_entry) else provider_entry
        if provider is None:
            continue
        providers.append(provider)
    if providers:
        register_companion_logic_features(manager, host, providers)
    return tuple(providers)


def bind_routed_feature_lifecycle(feature: Feature, host: object, lifecycle_spec: RoutedFeatureLifecycleSpec) -> TaskScheduler:
    """Bind runtime resources for a routed feature from one lifecycle spec."""
    runtime_spec = _resolve_routed_feature_runtime_spec(feature, host, lifecycle_spec)
    scheduler = setup_routed_runtime(feature, host, runtime_spec)
    runtime_attr = str(lifecycle_spec.runtime_spec_attr_name)
    if runtime_attr:
        setattr(feature, runtime_attr, runtime_spec)
    scheduler_attr = lifecycle_spec.scheduler_attr_name
    if scheduler_attr:
        setattr(feature, str(scheduler_attr), scheduler)
    return scheduler


def shutdown_routed_feature_lifecycle(feature: object, host: object, lifecycle_spec: RoutedFeatureLifecycleSpec) -> bool:
    """Shutdown runtime resources for a routed feature from one lifecycle spec."""
    runtime_spec = None
    runtime_attr = str(lifecycle_spec.runtime_spec_attr_name)
    if runtime_attr:
        runtime_spec = getattr(feature, runtime_attr, None)
    if runtime_spec is None:
        runtime_spec = lifecycle_spec.runtime_spec
    if runtime_spec is None:
        return False
    shutdown_routed_runtime(feature, host, runtime_spec)
    if runtime_attr:
        setattr(feature, runtime_attr, None)
    scheduler_attr = lifecycle_spec.scheduler_attr_name
    if scheduler_attr:
        setattr(feature, str(scheduler_attr), None)
    return True


def register_feature_companions(feature: object, host: object, *, companion_providers: Sequence[object | Callable[[], object]] = ()) -> tuple[object, ...]:
    """Register companion features/providers on the owning feature manager.

    Entries in *companion_providers* can be provider instances or zero-arg factories.
    """
    if not companion_providers:
        return ()
    manager = getattr(feature, "_feature_manager", None)
    if manager is None:
        return ()
    providers: list[object] = []
    for provider_entry in companion_providers:
        provider = provider_entry() if callable(provider_entry) else provider_entry
        if provider is None:
            continue
        providers.append(provider)
    if providers:
        register_companion_logic_features(manager, host, providers)
    return tuple(providers)


def bind_feature_runtime(
    feature: Feature,
    host: object,
    *,
    runtime_spec: RoutedRuntimeSpec,
    runtime_spec_attr_name: str = "_runtime_spec",
    scheduler_attr_name: str | None = None,
    bind_escape_to_exit_scene: str | None = None,
) -> TaskScheduler:
    """Bind routed runtime and optional Escape->exit action wiring.

    This composes setup_routed_runtime with common feature-side attribute storage
    so feature bind_runtime methods stay short and declarative.
    """
    scheduler = setup_routed_runtime(feature, host, runtime_spec)
    if runtime_spec_attr_name:
        setattr(feature, str(runtime_spec_attr_name), runtime_spec)
    if scheduler_attr_name:
        setattr(feature, str(scheduler_attr_name), scheduler)
    if bind_escape_to_exit_scene is not None:
        app_actions = getattr(getattr(host, "app", None), "actions", None)
        bind_global_key = getattr(app_actions, "bind_global_key", None)
        if callable(bind_global_key):
            bind_global_key(pygame.K_ESCAPE, "exit", scene=str(bind_escape_to_exit_scene))
    return scheduler


def shutdown_feature_runtime(
    feature: object,
    host: object,
    *,
    runtime_spec: RoutedRuntimeSpec | None = None,
    runtime_spec_attr_name: str = "_runtime_spec",
    scheduler_attr_name: str | None = None,
    bind_escape_to_exit_scene: str | None = None,
) -> bool:
    """Shutdown routed runtime and optional Escape->exit action unbinding."""
    resolved_runtime_spec = runtime_spec
    if resolved_runtime_spec is None and runtime_spec_attr_name:
        resolved_runtime_spec = getattr(feature, str(runtime_spec_attr_name), None)
    if resolved_runtime_spec is None:
        return False
    shutdown_routed_runtime(feature, host, resolved_runtime_spec)
    if runtime_spec_attr_name:
        setattr(feature, str(runtime_spec_attr_name), None)
    if scheduler_attr_name:
        setattr(feature, str(scheduler_attr_name), None)
    if bind_escape_to_exit_scene is not None:
        app_actions = getattr(getattr(host, "app", None), "actions", None)
        unbind_global_key = getattr(app_actions, "unbind_global_key", None)
        if callable(unbind_global_key):
            unbind_global_key(pygame.K_ESCAPE, "exit", scene=str(bind_escape_to_exit_scene))
    return True












class TabLayoutContext:
    """Cursor-tracking helper for building tab content layouts.

    Carries window, control list, pad, x, and y cursor so tab build
    methods describe *what* to place rather than tracking coordinates
    manually.  Call ``build()`` to retrieve the accumulated control list.

    Usage::

        ctx = TabLayoutContext(self.window, rect)
        ctx.add_label("my_lbl", 22, "Hello")
        ctx.add_button_row(height=28, gap=8, specs=(...))
        return ctx.build()
    """

    def __init__(self, window: WindowControl, rect: Rect, *, pad: int = 8) -> None:
        self._window = window
        self._rect = Rect(rect)
        self._pad = int(pad)
        self._controls: list[UiNode] = []
        self._x = rect.left + self._pad
        self._y = rect.top + self._pad
        self._w = rect.width - self._pad * 2

    # ------------------------------------------------------------------
    # Read-only geometry accessors
    # ------------------------------------------------------------------

    @property
    def x(self) -> int:
        """Left x position for content (rect.left + pad)."""
        return self._x

    @property
    def y(self) -> int:
        """Current y cursor position."""
        return self._y

    @property
    def width(self) -> int:
        """Content width (rect.width - pad * 2)."""
        return self._w

    @property
    def pad(self) -> int:
        """Padding value supplied at construction."""
        return self._pad

    # ------------------------------------------------------------------
    # Control placement helpers
    # ------------------------------------------------------------------

    def add_control(self, control: UiNode) -> UiNode:
        """Add an already-constructed control to the window and control list.

        Does **not** advance the y cursor — call ``advance(n)`` afterwards.
        """
        return add_window_control(self._window, self._controls, control)

    def add_label(
        self,
        control_id: str,
        height: int,
        text: str,
        *,
        width: int | None = None,
        advance: int | None = None,
        align: str = "left",
    ) -> UiNode:
        """Add a label at the current cursor and advance y.

        *width* defaults to the full content width (``self.width``).
        *advance* defaults to ``height + 8``.  Pass ``advance=0`` to keep y
        unchanged (useful when placing a label beside another control).
        """
        w = int(width) if width is not None else self._w
        ctrl = add_window_label(
            self._window,
            self._controls,
            str(control_id),
            Rect(self._x, self._y, w, int(height)),
            str(text),
            align=str(align),
        )
        self._y += int(advance) if advance is not None else int(height) + 8
        return ctrl

    def add_button(
        self,
        control_id: str,
        width: int,
        height: int,
        text: str,
        on_click: Callable[[], None] | None,
        *,
        style: str | None = None,
        x_offset: int = 0,
        advance: int | None = None,
    ) -> UiNode:
        """Add a button at the current cursor and advance y.

        *x_offset* shifts the button right of the standard left margin.
        *advance* defaults to ``height + 8``.
        """
        ctrl = add_window_button(
            self._window,
            self._controls,
            str(control_id),
            Rect(self._x + int(x_offset), self._y, int(width), int(height)),
            str(text),
            on_click,
            style=style,
        )
        self._y += int(advance) if advance is not None else int(height) + 8
        return ctrl

    def add_button_row(
        self,
        *,
        height: int,
        gap: int,
        specs: Sequence[
            tuple[str, str, Callable[[], None] | None]
            | tuple[str, str, Callable[[], None] | None, str]
        ],
        width: int | None = None,
        advance: int | None = None,
    ) -> tuple[UiNode, ...]:
        """Add a horizontal button row at the current cursor and advance y.

        *width* is the per-button width.  *advance* defaults to ``height + 8``.
        """
        result = add_window_button_row(
            self._window,
            self._controls,
            x=self._x,
            y=self._y,
            width=int(width) if width is not None else self._w,
            height=int(height),
            gap=int(gap),
            specs=specs,
        )
        self._y += int(advance) if advance is not None else int(height) + 8
        return result

    def advance(self, amount: int) -> int:
        """Advance the y cursor by *amount* and return the new y."""
        self._y += int(amount)
        return self._y

    def remaining_height(self, *, margin: int = 0) -> int:
        """Return remaining vertical space to rect.bottom, minus optional margin."""
        return int(self._rect.bottom - self._y - int(margin))

    def build(self) -> list[UiNode]:
        """Return a copy of created controls for the caller."""
        return list(self._controls)


def make_window_toggle_spec(
    key: str,
    feature_attribute_name: str,
    *,
    task_panel_slot_index: int | None = None,
    task_panel_label: str | None = None,
    task_panel_style: str = "round",
    action_label: str | None = None,
    action_name: str | None = None,
    task_panel_toggle_button_id: str | None = None,
    toggle_attribute_name: str | None = None,
    accessibility_label: str | None = None,
    window_effects: dict | None = None,
    titlebar_controls: WindowTitlebarControlsSpec | None = None,
) -> WindowSpec:
    """Build a WindowSpec with conventional defaults for demo/host window toggles."""
    return _make_window_toggle_spec(
        window_spec_cls=WindowSpec,
        key=key,
        feature_attribute_name=feature_attribute_name,
        task_panel_slot_index=task_panel_slot_index,
        task_panel_label=task_panel_label,
        task_panel_style=task_panel_style,
        action_label=action_label,
        action_name=action_name,
        task_panel_toggle_button_id=task_panel_toggle_button_id,
        toggle_attribute_name=toggle_attribute_name,
        accessibility_label=accessibility_label,
        window_effects=window_effects or {},
        titlebar_controls=titlebar_controls,
    )


def make_scene_nav_action(
    action_id: str,
    *,
    label: str,
    target_scene: str,
    category: str = "Scenes",
) -> ActionSpec:
    """Build a scene-navigation ActionSpec with consistent defaults."""
    return _make_scene_nav_action(
        action_spec_cls=ActionSpec,
        action_id=action_id,
        label=label,
        target_scene=target_scene,
        category=category,
    )


def make_exit_action(
    action_id: str = "exit",
    *,
    label: str = "Exit",
    category: str = "File",
) -> ActionSpec:
    """Build a standard exit ActionSpec."""
    return _make_exit_action(
        action_spec_cls=ActionSpec,
        action_id=action_id,
        label=label,
        category=category,
    )


def make_palette_toggle_action(
    action_id: str = "palette_toggle",
    *,
    label: str = "Toggle Command Palette",
    key: int | None = None,
) -> ActionSpec:
    """Build a standard command-palette toggle ActionSpec."""
    return _make_palette_toggle_action(
        action_spec_cls=ActionSpec,
        action_id=action_id,
        label=label,
        key=key,
    )


def make_static_accessibility_spec(
    control_attr: str,
    *,
    label: str,
    role: str = "button",
) -> StaticAccessibilitySpec:
    """Build a StaticAccessibilitySpec with a role default suitable for buttons."""
    return _make_static_accessibility_spec(
        static_accessibility_spec_cls=StaticAccessibilitySpec,
        control_attr=control_attr,
        label=label,
        role=role,
    )


def build_feature_specs(entries: Sequence[tuple[str, Callable[[], object]] | FeatureSpec]) -> tuple[FeatureSpec, ...]:
    """Build FeatureSpec values from shorthand tuples or existing FeatureSpec instances.

    Each entry can be either:
    - ``FeatureSpec(attr_name=..., factory=...)``
    - ``(attr_name, factory)``
    """
    return _build_feature_specs(entries, feature_spec_cls=FeatureSpec)


def build_feature_window_bundle_specs(
    entries: Sequence[FeatureWindowBundleBindingSpec | FeatureSpec | WindowSpec],
) -> tuple[tuple[FeatureSpec, ...], tuple[WindowSpec, ...]]:
    """Build parallel (FeatureSpec, WindowSpec) tuples from bundle entries.

    Each ``FeatureWindowBundleBindingSpec`` expands into one ``FeatureSpec`` and one
    ``WindowSpec``.  Pre-built ``FeatureSpec`` or ``WindowSpec`` entries are routed to
    their respective output tuple — a bare ``FeatureSpec`` passes through without
    producing a window entry, and a bare ``WindowSpec`` passes through without producing
    a feature entry.
    """
    return _build_feature_window_bundle_specs(
        entries,
        feature_spec_cls=FeatureSpec,
        window_spec_cls=WindowSpec,
        make_window_toggle_spec_fn=make_window_toggle_spec,
    )


def build_window_toggle_specs(bindings: Sequence[WindowToggleBindingSpec | WindowSpec]) -> tuple[WindowSpec, ...]:
    """Build WindowSpec values from WindowToggleBindingSpec entries.

    Entries may also include pre-built WindowSpec instances for mixed workflows.
    """
    return _build_window_toggle_specs(
        bindings,
        window_spec_cls=WindowSpec,
        make_window_toggle_spec_fn=make_window_toggle_spec,
    )


def build_scene_nav_actions(
    nav_entries: Sequence[tuple[str, str, str] | ActionSpec],
    *,
    category: str = "Scenes",
) -> tuple[ActionSpec, ...]:
    """Build scene-navigation ActionSpec values from shorthand tuples.

    Each tuple entry is ``(action_id, label, target_scene)``.
    Pre-built ActionSpec entries are passed through unchanged.
    """
    return _build_scene_nav_actions(
        nav_entries,
        action_spec_cls=ActionSpec,
        make_scene_nav_action_fn=make_scene_nav_action,
        category=category,
    )


def build_action_specs(entries: Sequence[ActionBindingSpec | ActionSpec]) -> tuple[ActionSpec, ...]:
    """Build ActionSpec values from ActionBindingSpec entries.

    Supports common action kinds:
    - ``exit``
    - ``scene_nav`` (requires ``target``)
    - ``palette_toggle``

    Pre-built ActionSpec entries are passed through unchanged.
    """
    return _build_action_specs(
        entries,
        action_spec_cls=ActionSpec,
        make_exit_action_fn=make_exit_action,
        make_scene_nav_action_fn=make_scene_nav_action,
        make_palette_toggle_action_fn=make_palette_toggle_action,
    )


def build_static_accessibility_specs(
    entries: Sequence[tuple[str, str] | StaticAccessibilitySpec],
    *,
    role: str = "button",
) -> tuple[StaticAccessibilitySpec, ...]:
    """Build StaticAccessibilitySpec values from shorthand tuples.

    Each tuple entry is ``(control_attr, label)`` and uses the shared *role*.
    Pre-built StaticAccessibilitySpec entries are passed through unchanged.
    """
    return _build_static_accessibility_specs(
        entries,
        static_accessibility_spec_cls=StaticAccessibilitySpec,
        make_static_accessibility_spec_fn=make_static_accessibility_spec,
        role=role,
    )


def build_scene_setup_specs(
    entries: Sequence[SceneSetupBindingSpec | SceneSetupSpec | tuple],
    *,
    default_transition_style: SceneTransitionStyle | None = None,
    default_transition_duration: float | None = None,
    initial_scene_name: str | None = None,
) -> tuple[SceneSetupSpec, ...]:
    """Build SceneSetupSpec values from shorthand tuples or binding specs.

    Supported tuple forms:
    - ``(name, pretty_name)``
    - ``(name, pretty_name, transition_style)``
    - ``(name, pretty_name, transition_style, transition_duration)``
    """
    return _build_scene_setup_specs(
        entries,
        scene_setup_binding_spec_cls=SceneSetupBindingSpec,
        scene_setup_spec_cls=SceneSetupSpec,
        default_transition_style=default_transition_style,
        default_transition_duration=default_transition_duration,
        initial_scene_name=initial_scene_name,
    )


def build_runtime_scene_specs(
    entries: Sequence[RuntimeSceneBindingSpec | RuntimeSceneSpec | str | tuple],
    *,
    pristine_asset: str | None = None,
    bind_escape_to_exit: bool = False,
) -> tuple[RuntimeSceneSpec, ...]:
    """Build RuntimeSceneSpec values from shorthand scene names or tuples.

    Supported tuple forms:
    - ``(scene_name, pristine_asset)``
    - ``(scene_name, pristine_asset, bind_escape_to_exit)``
    - ``(scene_name, pristine_asset, bind_escape_to_exit)``
    """
    return _build_runtime_scene_specs(
        entries,
        runtime_scene_binding_spec_cls=RuntimeSceneBindingSpec,
        runtime_scene_spec_cls=RuntimeSceneSpec,
        pristine_asset=pristine_asset,
        bind_escape_to_exit=bind_escape_to_exit,
    )


def build_scene_root_specs(entries: Sequence[SceneRootBindingSpec | SceneRootSpec | tuple[str, str] | tuple[str, str, bool]]) -> tuple[SceneRootSpec, ...]:
    """Build SceneRootSpec values from shorthand tuples or binding specs."""
    return _build_scene_root_specs(
        entries,
        scene_root_binding_spec_cls=SceneRootBindingSpec,
        scene_root_spec_cls=SceneRootSpec,
    )


def build_cursor_specs(
    entries: Sequence[CursorBindingSpec | CursorSpec | tuple[str, str] | tuple[str, str, tuple[int, int]]],
    *,
    default_hotspot: tuple[int, int] = (0, 0),
) -> tuple[CursorSpec, ...]:
    """Build CursorSpec values from shorthand tuples or CursorBindingSpec entries."""
    return _build_cursor_specs(
        entries,
        cursor_binding_spec_cls=CursorBindingSpec,
        cursor_spec_cls=CursorSpec,
        default_hotspot=default_hotspot,
    )


def build_font_role_specs(
    entries: Sequence[FontRoleBindingSpec | tuple[str, int, str] | tuple[str, int, str, bool, bool] | Mapping[str, Mapping[str, object]]],
) -> tuple[dict, ...]:
    """Build ``HostApplicationConfig.font_role_specs`` from compact role entries.

    The return shape matches what ``setup_standard_font_roles(..., *role_specs)``
    expects: a tuple of role-mapping dict blocks.
    """
    return _build_font_role_specs(
        entries,
        font_role_binding_spec_cls=FontRoleBindingSpec,
        # isinstance-only injection target; Mapping is abstract by design, so
        # mypy's type-abstract check does not apply to this handoff.
        mapping_cls=Mapping,  # type: ignore[type-abstract]
    )


def build_scene_bundle_specs(
    entries: Sequence[
        SceneBundleBindingSpec
        | SceneSetupSpec
        | RuntimeSceneSpec
        | SceneRootSpec
        | ActionSpec
    ],
    *,
    default_transition_style: SceneTransitionStyle | None = None,
    default_transition_duration: float | None = None,
    default_nav_category: str = "Scenes",
    initial_scene_name: str | None = None,
) -> tuple[tuple[SceneSetupSpec, ...], tuple[RuntimeSceneSpec, ...], tuple[SceneRootSpec, ...], tuple[ActionSpec, ...]]:
    """Build scene setup/runtime/root/action collections from scene bundles.

    Supports mixed input entries so callers can combine bundle shorthand with
    passthrough prebuilt spec instances.
    """
    return _build_scene_bundle_specs(
        entries,
        scene_setup_spec_cls=SceneSetupSpec,
        runtime_scene_spec_cls=RuntimeSceneSpec,
        scene_root_spec_cls=SceneRootSpec,
        action_spec_cls=ActionSpec,
        default_transition_style=default_transition_style,
        default_transition_duration=default_transition_duration,
        default_nav_category=default_nav_category,
        initial_scene_name=initial_scene_name,
    )


def build_host_application_config(
    config: HostApplicationBindingSpec | HostApplicationConfig,
) -> HostApplicationConfig:
    """Build HostApplicationConfig from one host-level binding spec.

    Accepts an already built HostApplicationConfig as passthrough for
    advanced workflows that still want a unified call site.
    """
    return _build_host_application_config(
        config,
        host_application_binding_spec_cls=HostApplicationBindingSpec,
        host_application_config_cls=HostApplicationConfig,
        telemetry_config_cls=TelemetryConfig,
        build_scene_bundle_specs_fn=build_scene_bundle_specs,
        build_scene_setup_specs_fn=build_scene_setup_specs,
        build_runtime_scene_specs_fn=build_runtime_scene_specs,
        build_action_specs_fn=build_action_specs,
        build_scene_root_specs_fn=build_scene_root_specs,
        build_feature_window_bundle_specs_fn=build_feature_window_bundle_specs,
        build_feature_specs_fn=build_feature_specs,
        build_window_toggle_specs_fn=build_window_toggle_specs,
        build_font_role_specs_fn=build_font_role_specs,
        build_cursor_specs_fn=build_cursor_specs,
        build_static_accessibility_specs_fn=build_static_accessibility_specs,
    )


def instantiate_features_from_specs(host: object, feature_specs: Sequence[FeatureSpec]) -> None:
    """Instantiate feature objects from specs and attach them to host attributes."""
    _instantiate_features_from_specs(host, feature_specs)


def register_features_from_specs(app: GuiApplication, host: object, feature_specs: Sequence[FeatureSpec]) -> None:
    """Register instantiated host feature attributes to the application."""
    _register_features_from_specs(app, host, feature_specs)


def register_window_presentation_specs(
    window_presentation: FeatureWindowPresentationModel, window_specs: Sequence[WindowSpec]
) -> None:
    """Register feature-window presentation bindings from declarative window specs."""
    _register_window_presentation_specs(window_presentation, window_specs)


def register_window_tab_builders(
    tab_manager: TabPanelManager,
    feature: object,
    host: object,
    rect: Rect,
    tab_specs: Iterable[tuple[str, str]],
) -> None:
    """Register tab content builders from declarative (tab_key, builder_attr) specs."""
    _register_window_tab_builders(tab_manager, feature, host, rect, tab_specs)


def build_tab_builder_specs(
    tab_entries: Sequence[tuple[str, str]],
    *,
    builder_prefix: str = "_build_",
    builder_suffix: str = "_tab",
) -> tuple[TabBuilderSpec, ...]:
    """Build TabBuilderSpec values from (key, label) entries with builder naming convention."""
    return tuple(
        TabBuilderSpec(
            key=str(tab_key),
            label=str(tab_label),
            builder_attr=f"{builder_prefix}{tab_key}{builder_suffix}",
        )
        for tab_key, tab_label in tab_entries
    )


def create_tab_control_from_specs(
    control_id: str,
    rect: Rect,
    tab_specs: Sequence[TabBuilderSpec],
    *,
    selected_key: str,
    on_change: Callable[[str], None] | None,
) -> TabControl:
    """Create a TabControl from declarative tab specs."""
    return _create_tab_control_from_specs(
        control_id,
        rect,
        tab_specs,
        selected_key=selected_key,
        on_change=on_change,
    )


def compute_tabbed_window_layout(
    content_rect: Rect,
    *,
    tab_height: int,
    tab_rows: int = 2,
    padding: int = 0,
    min_content_height: int = 60,
) -> tuple[Rect, Rect]:
    """Return (tab_rect, tab_content_rect) for a tabbed window content surface."""
    return _compute_tabbed_window_layout(
        content_rect,
        tab_height=tab_height,
        tab_rows=tab_rows,
        padding=padding,
        min_content_height=min_content_height,
    )


def register_window_tab_builder_specs(
    tab_manager: TabPanelManager,
    feature: object,
    host: object,
    rect: Rect,
    tab_specs: Sequence[TabBuilderSpec],
) -> None:
    """Register tab content builders from TabBuilderSpec definitions."""
    _register_window_tab_builder_specs(tab_manager, feature, host, rect, tab_specs)


def setup_feature_presenter_tabs(
    presenter: WindowPresenter,
    *,
    control_id: str,
    tab_rect: Rect,
    tab_specs: Sequence[TabBuilderSpec],
    selected_key: str,
    on_change: Callable[[str], None] | None,
    tab_manager: TabPanelManager,
    feature: object,
    host: object,
    tab_content_rect: Rect,
) -> TabControl:
    """Create, attach, and register feature tab controls/builders in one call."""
    return _setup_feature_presenter_tabs(
        presenter,
        control_id=control_id,
        tab_rect=tab_rect,
        tab_specs=tab_specs,
        selected_key=selected_key,
        on_change=on_change,
        tab_manager=tab_manager,
        feature=feature,
        host=host,
        tab_content_rect=tab_content_rect,
    )


def setup_feature_presenter_tabs_from_window_content(
    presenter: WindowPresenter,
    *,
    window: WindowControl,
    spec: TabbedPresenterSpec,
    tab_specs: Sequence[TabBuilderSpec],
    on_change: Callable[[str], None] | None,
    tab_manager: TabPanelManager,
    feature: object,
    host: object,
    on_activate_callbacks: Sequence[tuple[str, Callable[[], None]]] = (),
) -> TabControl:
    """Compute tab layout from ``window.content_rect`` and wire presenter tabs.

    This wraps ``compute_tabbed_window_layout`` and ``setup_feature_presenter_tabs``
    so presenter ``on_create`` implementations can stay declarative and avoid
    repeated geometry and callback boilerplate.
    """
    return _setup_feature_presenter_tabs_from_window_content(
        presenter,
        window=window,
        spec=spec,
        tab_specs=tab_specs,
        on_change=on_change,
        tab_manager=tab_manager,
        feature=feature,
        host=host,
        on_activate_callbacks=on_activate_callbacks,
        compute_tabbed_window_layout_fn=compute_tabbed_window_layout,
        setup_feature_presenter_tabs_fn=setup_feature_presenter_tabs,
    )


def register_tab_update_handlers(
    router: ActiveTabUpdateRouter,
    handlers: Sequence[tuple[str, Callable[..., object]]],
) -> None:
    """Register multiple active-tab update handlers on a router."""
    _register_tab_update_handlers(router, handlers)


def create_presented_anchored_window(
    host: object,
    *,
    control_id: str,
    title: str,
    size: tuple[int, int],
    anchor: str,
    margin: tuple[int, int],
    presenter: WindowPresenter,
    window_control_cls: type[WindowControl] = WindowControl,
    use_frame_backdrop: bool = True,
    titlebar_controls: WindowTitlebarControlsSpec | dict | None = None,
    virtual_resolution: tuple[int, int] | None = None,
) -> WindowControl:
    """Create an anchored window and attach a presenter in one call."""
    return _create_presented_anchored_window(
        host,
        control_id=control_id,
        title=title,
        size=size,
        anchor=anchor,
        margin=margin,
        presenter=presenter,
        window_control_cls=window_control_cls,
        use_frame_backdrop=use_frame_backdrop,
        titlebar_controls=titlebar_controls,
        virtual_resolution=virtual_resolution,
        create_anchored_feature_window_fn=create_anchored_feature_window,
    )


def create_presented_window_from_spec(
    host: object,
    *,
    presenter: WindowPresenter,
    spec: AnchoredWindowSpec,
    window_control_cls: type[WindowControl] = WindowControl,
) -> WindowControl:
    """Create and attach a presenter-backed anchored window from a typed spec."""
    return _create_presented_window_from_spec(
        host,
        presenter=presenter,
        spec=spec,
        window_control_cls=window_control_cls,
        create_presented_anchored_window_fn=create_presented_anchored_window,
    )


def create_feature_presented_window(
    host: object,
    *,
    feature: object,
    presenter_cls: Callable[..., WindowPresenter],
    spec: AnchoredWindowSpec,
    window_control_cls: type[WindowControl] = WindowControl,
) -> WindowControl:
    """Instantiate presenter from (feature, host) and create an anchored window from spec."""
    return _create_feature_presented_window(
        host,
        feature=feature,
        presenter_cls=presenter_cls,
        spec=spec,
        window_control_cls=window_control_cls,
        create_presented_window_from_spec_fn=create_presented_window_from_spec,
    )


def configure_routed_feature_runtime(
    feature: Feature,
    host: object,
    *,
    scene_name: str = "main",
    scheduler_attr_name: str = "scheduler",
    scheduler_dispatch_limit: int | None = None,
    logic_bindings: Sequence[LogicBindingSpec] = (),
    companion_providers: Iterable[Callable[[], Any]] = (),
) -> TaskScheduler:
    """Single routed-runtime entrypoint for scheduler, logic bindings, and companions."""
    return _configure_routed_feature_runtime(
        feature,
        host,
        ensure_scene_scheduler_fn=ensure_scene_scheduler,
        scene_name=scene_name,
        scheduler_attr_name=scheduler_attr_name,
        scheduler_dispatch_limit=scheduler_dispatch_limit,
        logic_bindings=logic_bindings,
        companion_providers=companion_providers,
    )
