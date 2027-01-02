"""Generalized spec dataclasses for the data-driven runtime.

Extracted from :mod:`gui_do.features.runtime.assembly`, which re-exports
every name declared here so existing import paths keep resolving.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pygame import Rect

from ...app.display import ScreenMode
from ..lifecycle.window_effects import WindowEffectsSpec

if TYPE_CHECKING:
    from ...controls.base.ui_node import UiNode
    from ...controls.chrome.menu_bar_control import MenuEntry
    from ...persistence.scene_transition_manager import SceneTransitionStyle
    from ..lifecycle.presentation import FeatureWindowBinding, SceneSetupSpec
    from .models import TelemetryConfig
    from .systems_models import (
        CapabilityProviderSpec,
        CapabilityRequirementSpec,
        CheckpointSpec,
        ContractMigrationSpec,
        DurableOperationQueueSpec,
        EffectBindingSpec,
        ExecutionContextSpec,
        EventPipelineSpec,
        FeatureDependencySpec,
        HealthProbeSpec,
        ProjectionSpec,
        QoSPolicySpec,
        ReactiveGraphSpec,
        RecomputeNodeSpec,
        ReplaySpec,
        ReplacePolicySpec,
        RuntimePolicySpec,
        SagaSpec,
        WorkflowSpec,
        WorkloadBudgetSpec,
    )


@dataclass(frozen=True)
class FeatureSpec:
    """Declarative descriptor for a host-registered feature object."""
    attr_name: str
    factory: Callable[[], object]


@dataclass(frozen=True)
class WindowTitlebarControlsSpec:
    """Declarative titlebar button opt-in settings for WindowControl."""

    include_window_hide_image_button: bool = True
    menus_enabled: bool = True


@dataclass(frozen=True)
class WindowSpec:
    """Declarative descriptor for a feature window presentation binding."""
    key: str
    feature_attribute_name: str
    toggle_attribute_name: str
    action_name: str
    action_label: str
    task_panel_toggle_button_id: str
    task_panel_label: str
    task_panel_style: str
    task_panel_slot_index: int | None
    accessibility_label: str
    window_effects: WindowEffectsSpec | Mapping[str, bool] = field(
        default_factory=WindowEffectsSpec
    )
    titlebar_controls: WindowTitlebarControlsSpec | None = None
    startup_visible: bool = False


@dataclass(frozen=True)
class RuntimeSceneSpec:
    """Declarative descriptor for a runtime scene's startup behaviour."""
    scene_name: str
    pristine_asset: str | None = None
    bind_escape_to_exit: bool = False


@dataclass(frozen=True)
class ActionSpec:
    """Declarative descriptor for a host-level application action."""
    action_id: str
    label: str
    kind: str           # "exit" | "scene_nav" | "palette_toggle"
    target: str | None = None
    category: str | None = None
    key: int | None = None


@dataclass(frozen=True)
class StaticAccessibilitySpec:
    """Declarative descriptor for a static accessibility annotation on a host control."""
    control_attr: str
    role: str
    label: str


@dataclass(frozen=True)
class CursorSpec:
    """Declarative descriptor for a registered application cursor."""
    name: str
    path: str
    hotspot: tuple[int, int]


@dataclass(frozen=True)
class SceneRootSpec:
    """Declarative descriptor for a scene root panel created at bootstrap."""
    scene_name: str
    control_id: str
    draw_background: bool = False


@dataclass(frozen=True)
class AnchoredWindowSpec:
    """Declarative descriptor for a presenter-backed anchored feature window."""
    control_id: str
    title: str
    size: tuple[int, int]
    anchor: str
    margin: tuple[int, int]
    use_frame_backdrop: bool = True
    titlebar_controls: WindowTitlebarControlsSpec | None = None
    startup_visible: bool = False
    # Per-feature reference virtual resolution. The window is authored against
    # this reference; at runtime it is calibrated against the live display
    # geometry (fixed at bootstrap), so the feature scales up on larger screens
    # and down on smaller ones. ``None`` inherits the host/session resolution.
    virtual_resolution: tuple[int, int] | None = None


@dataclass(frozen=True)
class LogicBindingSpec:
    """Declarative descriptor mapping a routed-feature alias to a provider name."""
    alias: str
    provider_name: str


@dataclass(frozen=True)
class TaskPanelButtonSpec:
    """Declarative descriptor for a task-panel button owned by a host attribute."""
    attr_name: str
    control_id: str
    label: str
    on_click: Callable[[], object]
    slot_index: int | None = None
    style: str = "angle"


@dataclass(frozen=True)
class RightAnchoredTaskPanelButtonSpec:
    """Declarative descriptor for a task-panel button anchored to the right edge."""

    attr_name: str
    control_id: str
    label: str
    on_click: Callable[[], object]
    width: int
    height: int
    top_offset: int
    right_padding: int = 16
    style: str = "angle"
    include_in_task_panel_focus_cycle: bool = True


@dataclass(frozen=True)
class TooltipBindingSpec:
    """Declarative descriptor mapping a target attribute to a tooltip message."""

    control_attr: str
    message: str


@dataclass(frozen=True)
class MenuStripSpec:
    """Declarative descriptor for attaching a unified menu strip.

    If scene_menu_opt_in is False, the scene is opted out of the menu strip.
    Default is True (opted in).
    """

    control_id: str
    scene_name: str
    scenes_shown: bool = True
    windows_shown: bool = True
    scene_menu_label: str = "Scene"
    window_menu_label: str = "Window"
    scene_menu_insert_index: int = 0
    window_menu_insert_index: int = 1
    scene_menu_mode: str = "add_all"  # add_all | opt_in
    scene_menu_opt_in_scene_names: Sequence[str] = field(default_factory=tuple)
    scene_menu_include_current_scene: bool = False
    static_entries: Sequence[MenuEntry] = field(default_factory=tuple)
    tools_exclude_labels: Sequence[str] = field(default_factory=tuple)
    # MenuStripControl discards the callback's return value; the ``object``
    # return type keeps both None-returning and any-returning callbacks
    # assignable (mypy callable covariance: None/bool <: object).
    on_window_toggled: Callable[[object, bool], object] | None = None
    tab_index: int = 0
    accessibility_role: str = "menubar"
    accessibility_label: str = "Menu strip"
    scene_menu_opt_in: bool = True


@dataclass(frozen=True)
class AutoSizedStyledLabelSpec:
    """Declarative descriptor for a styled label that auto-sizes to rendered text."""

    control_id: str
    text: str
    left: int
    top: int
    fallback_size: tuple[int, int]
    style_size: int = 64


@dataclass(frozen=True)
class ActionHotkeySpec:
    """Declarative descriptor for registering one action and optional key binding.

    If handler is None, the framework will resolve the action by name at
    runtime (for built-in actions).
    """

    action_name: str
    handler: Callable[[object], bool] | None = None
    key: int | None = None
    scene_name: str | None = None
    mod: int | None = None
    global_key: bool = False


@dataclass(frozen=True)
class ControlKeyBindingSpec:
    """Declarative key binding that activates a control by attribute name.

    The key is bound to the control's standard activation path (_invoke_click),
    which for ButtonControl calls on_click and for ToggleControl commits a toggle.
    No handler lambda is required — declare the key, the attribute that holds the
    control, and an optional scene scope.
    """

    key: int
    control_attr: str          # attribute on the feature instance holding the control
    action_name: str | None = None  # optional name in action registry; auto-generated if None
    scene_name: str | None = None   # optional scene scope for the key binding


@dataclass(frozen=True)
class SceneTaskPanelSpec:
    """Declarative descriptor for scene task-panel creation."""

    scene_name: str
    control_id: str
    height: int = 50
    hidden_peek_pixels: int = 6
    animation_step_px: int = 8
    dock_bottom: bool = True
    auto_hide: bool = True


@dataclass(frozen=True)
class TaskPanelSlotLayoutSpec:
    """Declarative descriptor for task-panel slot layout."""

    left: int = 16
    top_offset: int = 10
    item_width: int = 110
    item_height: int = 30
    spacing: int = 10
    horizontal: bool = True


@dataclass(frozen=True)
class TaskPanelWindowToggleGroupSpec:
    """Declarative placement policy for automatic task-panel window toggles.

    The group creates one toggle per managed window. Placement is explicit-first:
    - ``panel_rect_overrides`` maps window keys to panel-relative rectangles
      ``(left, top, width, height)`` for arbitrary placement.
    - Remaining windows fall back to layout slots, starting at ``flow_start_slot``.
    - ``flow_slot_assignments`` optionally pins specific windows to specific slots.
    """

    flow_start_slot: int = 0
    flow_slot_assignments: Mapping[str, int] = field(default_factory=dict)
    panel_rect_overrides: Mapping[str, tuple[int, int, int, int]] = field(default_factory=dict)


@dataclass(frozen=True)
class TaskPanelWindowTogglePlacement:
    """Resolved task-panel metadata for one auto-generated window toggle button."""

    window_key: str
    control_id: str
    panel_rect: Rect


@dataclass(frozen=True)
class PaletteInputBindSpec:
    """Declarative spec for a command palette input bind (toggle or action).

    Defines how one palette operation is triggered via keyboard, pointer button, or both.
    """

    action_name: str
    key: int | None = None
    pointer_button: int | None = None


@dataclass(frozen=True)
class SceneCommandPaletteSpec:
    """Declarative spec for command palette UX bindings.

    This spec models two independent input binds:
    - *toggle*: opens/closes the command palette itself.
    - *action*: while palette is open, toggles visibility of window entries
      under the pointer without dismissing the palette.

    Each bind is a PaletteInputBindSpec that specifies the action name, optional key,
    and optional pointer button. *scene_name* scopes all binds to one scene; pass
    ``None`` for global scope.
    """

    scene_name: str | None = None
    toggle: PaletteInputBindSpec = field(
        default_factory=lambda: PaletteInputBindSpec(action_name="command_palette_toggle")
    )
    action: PaletteInputBindSpec = field(
        default_factory=lambda: PaletteInputBindSpec(action_name="command_palette_action")
    )


@dataclass(frozen=True)
class TaskPanelSceneNavButtonSpec:
    """Declarative descriptor for a scene-navigation button on a task panel."""

    attr_name: str | None = None
    control_id: str = "scene_return"
    slot_index: int | None = None
    label: str = "Return"
    target_scene: str = "main"
    go_to_attr: str | None = None
    style: str = "angle"
    accessibility_role: str = "button"
    accessibility_label: str = "Return"
    tab_index: int = -1


@dataclass(frozen=True)
class SceneTaskPanelItemsResult:
    """Created controls from one scene task-panel composition pass."""

    scene_nav_buttons: tuple[UiNode, ...] = field(default_factory=tuple)
    window_toggle_controls: tuple[tuple[FeatureWindowBinding, UiNode], ...] = field(
        default_factory=tuple
    )
    window_toggle_placements: tuple[TaskPanelWindowTogglePlacement, ...] = field(
        default_factory=tuple
    )


@dataclass(frozen=True)
class EventSubscriptionSpec:
    """Declarative descriptor for a feature-managed event-bus subscription."""

    attr_name: str
    topic: str
    handler: Callable[[object], None]
    scope: str | None = None


@dataclass(frozen=True)
class ServiceBindingSpec:
    """Declarative descriptor for a service published into a feature runtime scope."""

    attr_name: str
    key: object
    factory: Callable[..., object]
    owned: bool = True


@dataclass(frozen=True)
class ServiceConsumerSpec:
    """Declarative descriptor for a service resolved from a feature runtime scope."""

    attr_name: str
    key: object
    required: bool = True


@dataclass(frozen=True)
class StoreSubscriptionSpec:
    """Declarative descriptor for subscribing to one AppStateStore key."""

    state_key: str
    handler: Callable[[object], object]
    store_attr_name: str = "state_store"
    service_key: object | None = None
    invoke_immediately: bool = False


@dataclass(frozen=True)
class StoreSelectorSpec:
    """Declarative descriptor for selector-backed AppStateStore observation."""

    selector: Callable[[Mapping[str, object]], object]
    handler: Callable[[object], object]
    store_attr_name: str = "state_store"
    service_key: object | None = None
    depends_on: Sequence[str] = field(default_factory=tuple)
    invoke_immediately: bool = False
    attr_name: str | None = None


@dataclass(frozen=True)
class ObservableEffectSpec:
    """Declarative descriptor for subscribing to any observable value."""

    handler: Callable[[object], object]
    observable_attr_name: str | None = None
    service_key: object | None = None
    observable_factory: Callable[..., object] | None = None
    invoke_immediately: bool = False


@dataclass(frozen=True)
class SignalEffectSpec:
    """Declarative descriptor for connecting one signal-like source."""

    handler: Callable[[object], object]
    signal_attr_name: str | None = None
    service_key: object | None = None
    signal_factory: Callable[..., object] | None = None
    once: bool = False


@dataclass(frozen=True)
class FailurePolicySpec:
    """Declarative descriptor for operation retry and timeout policy."""

    name: str
    retries: int = 0
    retry_delay_seconds: float = 0.0
    timeout_seconds: float | None = None
    publish_topic: str | None = None
    publish_scope: str | None = None


@dataclass(frozen=True)
class FeatureOperationSpec:
    """Declarative descriptor for one registered operation-bus handler."""

    name: str
    handler: Callable[..., object]
    failure_policy: str | None = None


@dataclass(frozen=True)
class ShortcutOverlaySpec:
    """Declarative descriptor for a feature-owned ShortcutHelpOverlay."""

    attr_name: str
    action_registry_attr: str | None = "action_registry"
    width: int = 600
    height: int = 440
    offset_x: int = 0
    offset_y: int = 0
    toggle_action_name: str | None = None
    toggle_key: int | None = None
    toggle_scene_name: str | None = None
    toggle_global_key: bool = False
    manual_shortcut_lines: Sequence[str] = field(default_factory=tuple)
    manual_section_title: str = "Keyboard"
    prepend_manual_shortcuts: bool = False
    manual_shortcuts_only: bool = False
    exclude_section_titles: Sequence[str] = field(default_factory=tuple)
    exclude_entry_labels: Sequence[str] = field(default_factory=tuple)


@dataclass(frozen=True)
class TaskPanelFocusToggleSpec:
    """Declarative descriptor for registering a scene task-panel focus toggle action."""

    action_name: str
    scene_name: str
    key: int


@dataclass(frozen=True)
class GlobalPointerActionSpec:
    """Declarative descriptor for a global pointer button -> action binding.

    The binding is routed before overlay, focus, active-window, feature, and scene
    dispatch, so it behaves like global key bindings (always first).
    """

    action_name: str
    button: int
    scene_name: str | None = None


@dataclass(frozen=True)
class RoutedRuntimeSpec:
    """Declarative descriptor for standard routed-feature runtime wiring."""

    scene_name: str = "main"
    scheduler_attr_name: str = "scheduler"
    scheduler_dispatch_limit: int | None = None
    runtime_scope_attr_name: str = "runtime_scope"
    logic_bindings: Sequence[LogicBindingSpec] = field(default_factory=tuple)
    service_bindings: Sequence[ServiceBindingSpec] = field(default_factory=tuple)
    service_consumers: Sequence[ServiceConsumerSpec] = field(default_factory=tuple)
    store_subscriptions: Sequence[StoreSubscriptionSpec] = field(default_factory=tuple)
    store_selectors: Sequence[StoreSelectorSpec] = field(default_factory=tuple)
    observable_effects: Sequence[ObservableEffectSpec] = field(default_factory=tuple)
    signal_effects: Sequence[SignalEffectSpec] = field(default_factory=tuple)
    operation_bus_attr_name: str | None = None
    operation_service_key: object | None = None
    failure_policies: Sequence[FailurePolicySpec] = field(default_factory=tuple)
    operations: Sequence[FeatureOperationSpec] = field(default_factory=tuple)
    action_hotkeys: Sequence[ActionHotkeySpec] = field(default_factory=tuple)
    control_key_bindings: Sequence[ControlKeyBindingSpec] = field(default_factory=tuple)
    event_subscriptions: Sequence[EventSubscriptionSpec] = field(default_factory=tuple)
    shortcut_overlays: Sequence[ShortcutOverlaySpec] = field(default_factory=tuple)
    task_panel_focus_toggles: Sequence[TaskPanelFocusToggleSpec] = field(default_factory=tuple)
    global_pointer_actions: Sequence[GlobalPointerActionSpec] = field(default_factory=tuple)
    feature_dependencies: Sequence[FeatureDependencySpec] = field(default_factory=tuple)
    execution_context_spec: ExecutionContextSpec | None = None
    execution_context_attr_name: str | None = None
    budget_spec: WorkloadBudgetSpec | None = None
    budget_attr_name: str | None = None
    checkpoint_spec: CheckpointSpec | None = None
    checkpoint_attr_name: str | None = None
    saga_specs: Sequence[SagaSpec] = field(default_factory=tuple)
    saga_attr_name: str | None = None
    reactive_graph_spec: ReactiveGraphSpec | None = None
    reactive_graph_attr_name: str | None = None
    migration_spec: ContractMigrationSpec | None = None
    migration_attr_name: str | None = None
    policy_specs: Sequence[RuntimePolicySpec] = field(default_factory=tuple)
    policy_attr_name: str | None = None
    effect_bindings: Sequence[EffectBindingSpec] = field(default_factory=tuple)
    effects_attr_name: str | None = None
    event_pipelines: Sequence[EventPipelineSpec] = field(default_factory=tuple)
    event_pipeline_attr_name: str | None = None
    durable_queue_spec: DurableOperationQueueSpec | None = None
    durable_queue_attr_name: str | None = None
    capability_providers: Sequence[CapabilityProviderSpec] = field(default_factory=tuple)
    capability_requirements: Sequence[CapabilityRequirementSpec] = field(default_factory=tuple)
    capability_attr_name: str | None = None
    projection_spec: ProjectionSpec | None = None
    projection_attr_name: str | None = None
    workflow_specs: Sequence[WorkflowSpec] = field(default_factory=tuple)
    workflow_attr_name: str | None = None
    recompute_nodes: Sequence[RecomputeNodeSpec] = field(default_factory=tuple)
    recompute_attr_name: str | None = None
    qos_policies: Sequence[QoSPolicySpec] = field(default_factory=tuple)
    qos_attr_name: str | None = None
    health_probes: Sequence[HealthProbeSpec] = field(default_factory=tuple)
    health_attr_name: str | None = None
    replay_spec: ReplaySpec | None = None
    replay_attr_name: str | None = None
    replace_policy: ReplacePolicySpec | None = None
    hot_swap_attr_name: str | None = None
    command_palette: SceneCommandPaletteSpec | None = None


@dataclass(frozen=True)
class RoutedFeatureLifecycleSpec:
    """Declarative lifecycle wiring for routed features.

    Combines optional companion-provider registration with runtime setup/teardown
    wiring so feature methods can stay thin and data-driven.
    """

    companion_providers: Sequence[object | Callable[[], object]] = field(default_factory=tuple)
    runtime_spec: RoutedRuntimeSpec | None = None
    runtime_spec_factory: Callable[[object, object], RoutedRuntimeSpec] | None = None
    runtime_spec_attr_name: str = "_runtime_spec"
    scheduler_attr_name: str | None = "scheduler"


@dataclass(frozen=True)
class FeatureWindowBundleBindingSpec:
    """Input descriptor pairing a feature factory with its window toggle metadata.

    Combines the FeatureSpec and WindowToggleBindingSpec declarations that typically
    appear together in ``feature_entries`` and ``window_entries``, so windowed features
    can be declared as a single self-contained entry.
    """

    feature_attribute_name: str
    factory: object  # Callable[[], object]
    window_key: str
    task_panel_slot_index: int | None = None
    task_panel_label: str | None = None
    task_panel_style: str = "round"
    action_label: str | None = None
    action_name: str | None = None
    task_panel_toggle_button_id: str | None = None
    toggle_attribute_name: str | None = None
    accessibility_label: str | None = None
    window_effects: WindowEffectsSpec | Mapping[str, bool] = field(
        default_factory=WindowEffectsSpec
    )
    titlebar_controls: WindowTitlebarControlsSpec | None = None


@dataclass(frozen=True)
class WindowToggleBindingSpec:
    """Input descriptor for building a WindowSpec with conventional defaults."""

    key: str
    feature_attribute_name: str
    task_panel_slot_index: int | None = None
    task_panel_label: str | None = None
    task_panel_style: str = "round"
    action_label: str | None = None
    action_name: str | None = None
    task_panel_toggle_button_id: str | None = None
    toggle_attribute_name: str | None = None
    accessibility_label: str | None = None
    window_effects: WindowEffectsSpec | Mapping[str, bool] = field(
        default_factory=WindowEffectsSpec
    )
    titlebar_controls: WindowTitlebarControlsSpec | None = None


@dataclass(frozen=True)
class SceneSetupBindingSpec:
    """Input descriptor for building SceneSetupSpec with common defaults."""

    name: str
    pretty_name: str | None = None
    transition_style: SceneTransitionStyle | None = None
    transition_duration: float | None = None
    tiling_enabled: bool = True
    tiling_gap: int | None = 16
    tiling_padding: int | None = 16
    tiling_avoid_task_panel: bool | None = True
    tiling_relayout: bool = False
    make_initial: bool = False


@dataclass(frozen=True)
class RuntimeSceneBindingSpec:
    """Input descriptor for building RuntimeSceneSpec with shorthand defaults."""

    scene_name: str
    pristine_asset: str | None = None
    bind_escape_to_exit: bool = False


@dataclass(frozen=True)
class SceneRootBindingSpec:
    """Input descriptor for building SceneRootSpec with shorthand defaults."""

    scene_name: str
    control_id: str
    draw_background: bool = False


@dataclass(frozen=True)
class CursorBindingSpec:
    """Input descriptor for building CursorSpec values with shorthand defaults."""

    name: str
    path: str
    hotspot: tuple[int, int] = (0, 0)


@dataclass(frozen=True)
class FontRoleBindingSpec:
    """Input descriptor for building one font role mapping entry."""

    role: str
    size: int
    font: str
    bold: bool = False
    italic: bool = False


@dataclass(frozen=True)
class ActionBindingSpec:
    """Input descriptor for building ActionSpec values from common action kinds."""

    kind: str  # "exit" | "scene_nav" | "palette_toggle"
    action_id: str
    label: str
    target: str | None = None
    category: str | None = None
    key: int | None = None


@dataclass(frozen=True)
class SceneBundleBindingSpec:
    """Input descriptor for building scene lifecycle/action/root bundles.

    A bundle can declare any combination of scene setup, runtime startup,
    navigation action, and scene-root creation for one scene.
    """

    scene_name: str
    pretty_name: str | None = None
    transition_style: SceneTransitionStyle | None = None
    transition_duration: float | None = None
    make_initial: bool = False
    tiling_enabled: bool = True
    tiling_gap: int | None = 16
    tiling_padding: int | None = 16
    tiling_avoid_task_panel: bool | None = True
    tiling_relayout: bool = False
    emit_scene_setup_spec: bool = True

    pristine_asset: str | None = None
    bind_escape_to_exit: bool = False
    emit_runtime_scene_spec: bool = True

    emit_nav_action_spec: bool = False
    nav_action_id: str | None = None
    nav_label: str | None = None
    nav_category: str | None = "Scenes"

    emit_scene_root_spec: bool = False
    scene_root_id: str | None = None
    scene_root_draw_background: bool = False


@dataclass(frozen=True)
class PaletteBindingSpec:
    """User-side declaration for command palette behavior.

    gui_do provides the command palette as a facility; this spec lets user code
    opt in/out of built-in Scene and Window entry groups independently, choose
    where those groups appear relative to custom entries, and provide custom
    entries via a user-defined callable.

    ``custom_entries_provider`` may accept either zero arguments or the active
    ``GuiApplication`` as one argument and should return a sequence of
    ``CommandEntry`` values.
    """

    enable_builtin_entries: bool = True
    include_scene_entries: bool = True
    include_window_entries: bool = True
    group_order: Sequence[str] = ("scenes", "windows", "custom")
    custom_entries_provider: Callable[..., Sequence[object]] | None = None
    connect_window_presentation: bool = True


@dataclass(frozen=True)
class HostApplicationBindingSpec:
    """Input descriptor for building a complete HostApplicationConfig."""

    display_size: tuple[int, int] | None
    window_title: str
    fonts: Mapping[str, object]
    initial_scene_name: str
    # --- Screen setup: the three primary knobs, then the legacy mode pair ---
    # display_size: None auto-detects the session-maximum resolution; a tuple
    #   declares the exact size (honoured in both FULLSCREEN and WINDOWED).
    # virtual_resolution: the standard reference features author against
    #   (None = identity). When the display is smaller than the reference the
    #   GUI scales down to match.
    # fullscreen: True/False force fullscreen/windowed; None defers to
    #   ``screen_mode``/``windowed_size``.
    virtual_resolution: tuple[int, int] | None = None
    fullscreen: bool | None = None
    screen_mode: ScreenMode = ScreenMode.FULLSCREEN
    windowed_size: tuple[int, int] | None = None
    scene_entries: Sequence[
        SceneSetupBindingSpec | SceneSetupSpec | tuple
    ] = field(default_factory=tuple)
    feature_entries: Sequence[
        tuple[str, Callable[[], object]] | FeatureSpec
    ] = field(default_factory=tuple)
    window_entries: Sequence[WindowToggleBindingSpec | WindowSpec] = field(default_factory=tuple)
    runtime_scene_entries: Sequence[
        RuntimeSceneBindingSpec | RuntimeSceneSpec | str | tuple
    ] = field(default_factory=tuple)
    action_entries: Sequence[ActionBindingSpec | ActionSpec] = field(default_factory=tuple)
    static_accessibility_entries: Sequence[
        tuple[str, str] | StaticAccessibilitySpec
    ] = field(default_factory=tuple)
    scene_bundle_entries: Sequence[
        SceneBundleBindingSpec | SceneSetupSpec | RuntimeSceneSpec | SceneRootSpec | ActionSpec
    ] = field(default_factory=tuple)
    feature_window_bundle_entries: Sequence[
        FeatureWindowBundleBindingSpec | FeatureSpec | WindowSpec
    ] = field(default_factory=tuple)
    font_role_entries: Sequence[
        FontRoleBindingSpec
        | tuple[str, int, str]
        | tuple[str, int, str, bool, bool]
        | Mapping[str, Mapping[str, object]]
    ] = field(default_factory=tuple)
    cursor_entries: Sequence[
        CursorBindingSpec | CursorSpec | tuple[str, str] | tuple[str, str, tuple[int, int]]
    ] = field(default_factory=tuple)
    scene_root_entries: Sequence[
        SceneRootBindingSpec | SceneRootSpec | tuple[str, str] | tuple[str, str, bool]
    ] = field(default_factory=tuple)
    telemetry: TelemetryConfig | None = None
    target_fps: int = 120
    scene_default_transition_style: SceneTransitionStyle | None = None
    scene_default_transition_duration: float | None = None
    runtime_default_pristine_asset: str | None = None
    runtime_default_bind_escape_to_exit: bool = False
    static_accessibility_role: str = "button"
    palette_spec: PaletteBindingSpec | None = None


@dataclass(frozen=True)
class AccessibilitySequenceSpec:
    """Declarative descriptor for tab-order/accessibility applied from object attributes."""
    control_attr: str
    role: str
    label: str


@dataclass(frozen=True)
class TabBuilderSpec:
    """Declarative descriptor for tab key/label and feature builder binding."""
    key: str
    label: str
    builder_attr: str


@dataclass(frozen=True)
class PresenterLabelSpec:
    """Declarative descriptor for a label placed by a tab-builder helper.

    Used with :meth:`~TabLayoutContext.add_label` via the ``_add_tab_labels_from_specs``
    helper pattern.  When *advance* is ``None`` the context's default advance
    (``height + 8``) is used.
    """

    control_id: str
    height: int
    text: str
    advance: int | None = None
    width: int | None = None
    x_offset: int = 0


@dataclass(frozen=True)
class PresenterButtonSpec:
    """Declarative descriptor for a button placed by a tab-builder helper.

    *handler_attr* is the name of the method on the presenter instance to
    call when the button is clicked.  Resolve it with ``getattr(self, spec.handler_attr)``
    before passing to :meth:`~TabLayoutContext.add_button`.
    """

    control_id: str
    width: int
    height: int
    text: str
    handler_attr: str
    advance: int | None = None
    x_offset: int = 0
    style: str | None = None
