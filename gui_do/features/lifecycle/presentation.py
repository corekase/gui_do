"""Presentation seam: window bindings, presentation models, scene setup, window creation."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ...app.virtual_resolution import VirtualResolution, resolve_virtual_size
from ...controls.chrome.menu_bar_control import (
    MenuStripControl,
    SceneMenuOptions,
    WindowMenuOptions,
)
from .window_effects import (
    _default_window_effects,
    minimize_window_menu_entries,
    normalize_window_effects_spec,
    raise_window_in_parent,
    set_window_visible_state,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from typing import Any

    from ...actions.action_registry import ActionRegistry
    from ...app.gui_application import GuiApplication
    from ...controls.base.ui_node import UiNode
    from ...controls.chrome.menu_bar_control import ContextMenuItem, MenuEntry
    from ...controls.chrome.window_control import WindowControl
    from ...persistence.scene_transition_manager import SceneTransitionManager, SceneTransitionStyle

    from .window_effects import WindowEffectsSpec

def resolve_scene_selection_callback(host: object) -> Callable[[str], None]:
    """Resolve scene-selection callback from host transitions, with app fallback."""
    scene_transitions = getattr(host, "scene_transitions", None)
    if scene_transitions is not None and hasattr(scene_transitions, "go"):
        return scene_transitions.go
    app = getattr(host, "app", None)
    if app is not None and hasattr(app, "switch_scene"):
        return app.switch_scene
    return lambda _scene_name: None


@dataclass(frozen=True)
class FeatureWindowBinding:
    """Declarative presentation metadata for a feature-owned demo window."""

    key: str
    feature_attribute_name: str
    toggle_attribute_name: str | None = None
    action_name: str | None = None
    action_label: str | None = None
    task_panel_toggle_button_id: str | None = None
    task_panel_label: str | None = None
    task_panel_style: str = "round"
    task_panel_slot_index: int | None = None
    accessibility_label: str | None = None
    window_effects: dict = field(default_factory=_default_window_effects)
    titlebar_controls: dict = field(default_factory=dict)
    startup_visible: bool = False


class FeatureWindowPresentationModel:
    """Resolve feature-owned windows and keep demo presentation state in sync."""

    def __init__(self, host: object, *, tile_windows: Callable[..., None] | None = None) -> None:
        self.host = host
        self._tile_windows = tile_windows
        self._bindings: OrderedDict[str, FeatureWindowBinding] = OrderedDict()
        self._bindings_by_control_id: dict[str, str] = {}
        self._bindings_by_window_object: dict[object, str] = {}
        self._window_object_by_key: dict[str, object] = {}

    @staticmethod
    def _normalize_titlebar_controls(spec: object | None) -> dict:
        if spec is None:
            return {
                "include_window_hide_image_button": True,
                "menus_enabled": True,
            }
        if isinstance(spec, dict):
            raw = spec
        else:
            raw = {
                "include_window_hide_image_button": getattr(
                    spec, "include_window_hide_image_button", None
                ),
                "menus_enabled": getattr(spec, "menus_enabled", None),
            }
        hide_value = raw.get("include_window_hide_image_button")
        menus_enabled_value = raw.get("menus_enabled")
        return {
            "include_window_hide_image_button": True if hide_value is None else bool(hide_value),
            "menus_enabled": True if menus_enabled_value is None else bool(menus_enabled_value),
        }

    @staticmethod
    def _window_binding_sort_key(binding: FeatureWindowBinding) -> tuple[int, str]:
        slot_index = getattr(binding, "task_panel_slot_index", None)
        if slot_index is None:
            return (10_000, str(getattr(binding, "key", "")))
        return (int(slot_index), str(getattr(binding, "key", "")))

    def _resolve_scene_name(self, scene_name: str | None = None) -> str | None:
        if scene_name is not None:
            resolved = str(scene_name).strip()
            return resolved or None
        app = getattr(self.host, "app", None)
        active_scene_name = str(getattr(app, "active_scene_name", "") or "").strip()
        return active_scene_name or None

    def _binding_scene_name(self, binding: FeatureWindowBinding) -> str | None:
        feature = getattr(self.host, binding.feature_attribute_name, None)
        if feature is None:
            return None
        scene_name = str(getattr(feature, "scene_name", "") or "").strip()
        if scene_name:
            return scene_name
        window = getattr(feature, "window", None)
        if window is None:
            return None
        window_scene_name = str(getattr(window, "scene_name", "") or "").strip()
        return window_scene_name or None

    def ordered_bindings(
        self, *, scene_name: str | None = None
    ) -> tuple[FeatureWindowBinding, ...]:
        """Return bindings in canonical order, optionally scoped to one scene."""
        target_scene = self._resolve_scene_name(scene_name)
        bindings = tuple(self._bindings.values())
        if target_scene is not None:
            filtered: list[FeatureWindowBinding] = []
            for binding in bindings:
                binding_scene = self._binding_scene_name(binding)
                if binding_scene is None or binding_scene == target_scene:
                    filtered.append(binding)
            bindings = tuple(filtered)
        with_slots = [b for b in bindings if getattr(b, "task_panel_slot_index", None) is not None]
        without_slots = [b for b in bindings if getattr(b, "task_panel_slot_index", None) is None]
        with_slots.sort(key=self._window_binding_sort_key)
        return (*with_slots, *without_slots)

    def _scene_contains_window(self, scene_name: str, window: object) -> bool:
        app = getattr(self.host, "app", None)
        if app is None:
            return False

        target_scene = None
        if str(getattr(app, "active_scene_name", "") or "") == str(scene_name):
            target_scene = getattr(app, "scene", None)
        if target_scene is None:
            runtimes = getattr(app, "_scenes", None)
            if isinstance(runtimes, dict):
                runtime = runtimes.get(str(scene_name))
                if runtime is not None:
                    target_scene = getattr(runtime, "scene", None)
        if target_scene is None:
            return False

        walk_nodes = getattr(target_scene, "_walk_nodes", None)
        if not callable(walk_nodes):
            return False
        return any(node is window for node in walk_nodes())

    def _window_matches_scene(self, window: object, scene_name: str | None) -> bool:
        if scene_name is None:
            return True
        window_scene = str(getattr(window, "scene_name", "") or "").strip()
        if window_scene:
            return window_scene == scene_name
        return self._scene_contains_window(scene_name, window)

    @staticmethod
    def _binding_menus_enabled(binding: FeatureWindowBinding) -> bool:
        titlebar_controls = getattr(binding, "titlebar_controls", {})
        if not isinstance(titlebar_controls, dict):
            return True
        return bool(titlebar_controls.get("menus_enabled", True))

    def menu_windows(
        self, *, scene_name: str | None = None
    ) -> tuple[tuple[FeatureWindowBinding, object], ...]:
        """Return canonical, menu-eligible (binding, window) pairs for shared window menus."""
        target_scene = self._resolve_scene_name(scene_name)
        ordered: list[tuple[FeatureWindowBinding, object]] = []
        for binding in self.ordered_bindings(scene_name=target_scene):
            if not self._binding_menus_enabled(binding):
                continue
            window = self.get_window(binding.key)
            if window is None:
                continue
            if not self._window_matches_scene(window, target_scene):
                continue
            ordered.append((binding, window))
        return tuple(ordered)

    def register_feature_window(
        self,
        key: str,
        *,
        feature_attribute_name: str,
        toggle_attribute_name: str | None = None,
        action_name: str | None = None,
        action_label: str | None = None,
        task_panel_toggle_button_id: str | None = None,
        task_panel_label: str | None = None,
        task_panel_style: str = "round",
        task_panel_slot_index: int | None = None,
        accessibility_label: str | None = None,
        window_effects: WindowEffectsSpec | Mapping[str, bool] | None = None,
        titlebar_controls: dict | None = None,
        startup_visible: bool = False,
    ) -> FeatureWindowBinding:
        binding = FeatureWindowBinding(
            key=str(key),
            feature_attribute_name=str(feature_attribute_name),
            toggle_attribute_name=(
                None if toggle_attribute_name is None else str(toggle_attribute_name)
            ),
            action_name=None if action_name is None else str(action_name),
            action_label=None if action_label is None else str(action_label),
            task_panel_toggle_button_id=(
                None if task_panel_toggle_button_id is None else str(task_panel_toggle_button_id)
            ),
            task_panel_label=None if task_panel_label is None else str(task_panel_label),
            task_panel_style=str(task_panel_style),
            task_panel_slot_index=(
                None if task_panel_slot_index is None else int(task_panel_slot_index)
            ),
            accessibility_label=None if accessibility_label is None else str(accessibility_label),
            window_effects=normalize_window_effects_spec(
                window_effects,
                operation="FeatureWindowPresentationModel.register_feature_window",
            ),
            titlebar_controls=self._normalize_titlebar_controls(titlebar_controls),
            startup_visible=bool(startup_visible),
        )
        self._bindings[binding.key] = binding
        return binding

    def bindings(self) -> tuple[FeatureWindowBinding, ...]:
        return tuple(self._bindings.values())

    def get_binding(self, key: str) -> FeatureWindowBinding:
        return self._bindings[str(key)]

    def get_window(self, key: str) -> object | None:
        binding = self.get_binding(key)
        feature = getattr(self.host, binding.feature_attribute_name, None)
        if feature is None:
            return None
        window = getattr(feature, "window", None)
        if window is None:
            return None
        # Keep per-window effects synchronized from declarative binding metadata.
        try:
            window.window_effects = normalize_window_effects_spec(
                binding.window_effects,
                operation="FeatureWindowPresentationModel.get_window",
            )
        except Exception:
            pass
        try:
            set_titlebar_controls = getattr(window, "set_titlebar_controls", None)
            if callable(set_titlebar_controls):
                set_titlebar_controls(dict(binding.titlebar_controls))
            else:
                window.titlebar_controls = dict(binding.titlebar_controls)
        except Exception:
            pass
        previous_window = self._window_object_by_key.get(binding.key)
        if previous_window is not None and previous_window is not window:
            self._bindings_by_window_object.pop(previous_window, None)
        control_id = getattr(window, "control_id", None)
        if control_id:
            self._bindings_by_control_id[str(control_id)] = binding.key
        self._bindings_by_window_object[window] = binding.key
        self._window_object_by_key[binding.key] = window
        return window

    def get_toggle(self, key: str) -> object | None:
        binding = self.get_binding(key)
        if binding.toggle_attribute_name is None:
            return None
        return getattr(self.host, binding.toggle_attribute_name, None)

    def set_visible(
        self, key: str, visible: bool, *, from_toggle: bool = False, focus_on_open: bool = True
    ) -> None:
        binding = self.get_binding(key)
        set_window_visible_state(
            self.get_window(key),
            visible,
            toggle=self.get_toggle(key),
            from_toggle=from_toggle,
            tile_windows=self._tile_windows,
            host=self.host,
            app=getattr(self.host, "app", None),
            binding=binding,
            focus_on_open=focus_on_open,
        )

    def show(self, key: str) -> None:
        window = self.get_window(key)
        if window is not None and getattr(window, "visible", False):
            app = getattr(self.host, "app", None)
            raise_window = getattr(app, "raise_window", None) if app is not None else None
            if callable(raise_window) and bool(raise_window(window)):
                return
            raise_window_in_parent(window)
            return
        self.set_visible(key, True)

    def toggle(self, key: str, *, from_toggle: bool = False) -> bool:
        window = self.get_window(key)
        next_visible = not bool(window is not None and getattr(window, "visible", False))
        self.set_visible(key, next_visible, from_toggle=from_toggle)
        return next_visible

    def sync_initial_visibility(self, *, visible: bool | None = None) -> None:
        for key in self._bindings:
            binding = self.get_binding(key)
            # Startup layout decides where a startup-visible window sits; only a user
            # open applies the top-snap focus action.
            self.set_visible(
                key,
                binding.startup_visible if visible is None else bool(visible),
                focus_on_open=False,
            )

    def _key_for_window(self, window: object) -> str | None:
        """Registered binding key for *window*, or None."""
        if window is None:
            return None
        key = self._bindings_by_window_object.get(window)
        if key is not None:
            return key
        control_id = str(getattr(window, "control_id", "")).strip()
        if control_id:
            key = self._bindings_by_control_id.get(control_id)
            if key is not None:
                return key
        for candidate_key in self._bindings:
            if self.get_window(candidate_key) is window:
                return candidate_key
        return None

    def has_window(self, window: object) -> bool:
        """True when *window* is registered with this presentation."""
        return self._key_for_window(window) is not None

    def has_task_bar_entry(self, window: object) -> bool:
        """True when *window* has a task bar / window-menu toggle entry.

        Registration alone is not enough: the demo's non-menu window is
        registered for lifecycle management but deliberately has no task bar
        toggle. Only bindings whose toggle control actually exists on the host
        are part of the shared window list.
        """
        key = self._key_for_window(window)
        if key is None:
            return False
        binding = self._bindings.get(key)
        toggle_attribute_name = getattr(binding, "toggle_attribute_name", None)
        if not toggle_attribute_name:
            return False
        return getattr(self.host, str(toggle_attribute_name), None) is not None

    def close_for_layout_drain(self, window: object) -> bool:
        """Hide a task-bar window for automatic layout drain, without re-tiling.

        The layout handler is already solving the remaining set; the normal
        visibility-tile callback is suppressed so closing a victim does not
        recurse into another solve. The window still gets its configured close
        effect and its toggle state is synced.
        """
        if not self.has_task_bar_entry(window):
            return False
        key = self._key_for_window(window)
        if key is None:
            return False
        binding = self.get_binding(key)
        set_window_visible_state(
            self.get_window(key),
            False,
            toggle=self.get_toggle(key),
            tile_windows=lambda: None,
            host=self.host,
            app=getattr(self.host, "app", None),
            binding=binding,
        )
        return True

    def toggle_window(self, window: object) -> bool:
        """Toggle a window by object reference, routing through the presentation model.

        Looks up the registered key for *window* by control_id so that the task
        panel toggle button and tile_windows are updated in sync.  Returns
        ``True`` if the window was found and toggled, ``False`` otherwise.
        """
        if window is None:
            return False
        key = self._bindings_by_window_object.get(window)
        if key is None:
            control_id = str(getattr(window, "control_id", "")).strip()
            key = self._bindings_by_control_id.get(control_id)
        if key is None:
            for candidate_key in self._bindings:
                w = self.get_window(candidate_key)
                if w is window:
                    key = candidate_key
                    break
        if key is None:
            return False
        self.toggle(key)
        return True

    def handle_window_toggle(self, window: object, next_visible: bool) -> bool:
        if window is None:
            return False
        key = self._bindings_by_window_object.get(window)
        if key is None:
            control_id = str(getattr(window, "control_id", "")).strip()
            key = self._bindings_by_control_id.get(control_id)
        if key is None:
            for candidate_key in self._bindings:
                candidate_window = self.get_window(candidate_key)
                if candidate_window is window:
                    key = candidate_key
                    break
        if key is None:
            return False
        self.set_visible(key, bool(next_visible))
        return True

    def action_callbacks(self) -> dict[str, Callable[[], None]]:
        callbacks: dict[str, Callable[[], None]] = {}
        for binding in self._bindings.values():
            if not binding.action_name:
                continue
            callbacks[binding.action_name] = self._make_toggle_callback(binding.key)
        return callbacks

    def _make_toggle_callback(self, key: str) -> Callable[[], None]:
        """Zero-arg toggle callback bound to *key*.

        A closure factory (not a default-arg lambda) so each binding captures
        its own key and the callback matches the declared zero-arg contract.
        """

        def _toggle() -> None:
            self.toggle(key)

        return _toggle

    def declare_actions(
        self, action_registry: ActionRegistry | None, *, category: str = "Windows"
    ) -> None:
        if action_registry is None:
            return
        for binding in self._bindings.values():
            if not binding.action_name or not binding.action_label:
                continue
            action_registry.declare(
                binding.action_name,
                binding.action_label,
                self._make_show_action(binding.key),
                category=category,
            )

    def _make_show_action(self, key: str) -> Callable[[Any, object | None], bool]:
        """Show-window handler matching the registry's ActionCallback shape.

        ``show`` returns None, so the handler shows the window and returns
        True explicitly instead of relying on the call's return value.
        """

        def _show_action(_ctx: Any, _ev: object | None) -> bool:
            self.show(key)
            return True

        return _show_action


class ScenePresentationModel:
    """Own scene roots and per-scene task panel provisioning for demo hosts."""

    def __init__(self, host: object) -> None:
        self.host = host
        self._roots: OrderedDict[str, object] = OrderedDict()
        self._task_panels: OrderedDict[str, object] = OrderedDict()

    def ensure_scene_root(
        self,
        scene_name: str,
        *,
        control_id: str,
        draw_background: bool = False,
    ) -> object:
        key = str(scene_name)
        root = self._roots.get(key)
        if root is not None:
            return root
        from pygame import Rect
        from ...controls.composite.panel_control import PanelControl

        screen_rect = getattr(self.host, "screen_rect", None)
        if screen_rect is None:
            screen = getattr(self.host, "screen", None)
            if screen is not None:
                screen_rect = screen.get_rect()
        if screen_rect is None:
            app = getattr(self.host, "app")
            screen_rect = getattr(app, "screen").get_rect()

        root = getattr(getattr(self.host, "app"), "add")(
            PanelControl(
                str(control_id),
                Rect(0, 0, int(screen_rect.width), int(screen_rect.height)),
                draw_background=bool(draw_background),
            ),
            scene_name=key,
        )
        self._roots[key] = root
        return root

    def get_scene_root(self, scene_name: str) -> object | None:
        return self._roots.get(str(scene_name))

    def register_scene_root(self, scene_name: str, root: object) -> None:
        self._roots[str(scene_name)] = root

    def ensure_scene_task_panel(
        self,
        scene_name: str,
        *,
        control_id: str,
        height: int = 50,
        hidden_peek_pixels: int = 6,
        animation_step_px: int = 8,
        dock_bottom: bool = True,
        auto_hide: bool = True,
    ) -> object:
        key = str(scene_name)
        panel = self._task_panels.get(key)
        if panel is not None:
            return panel
        from pygame import Rect
        from ...controls.chrome.task_panel_control import TaskPanelControl

        screen_rect = getattr(self.host, "screen_rect", None)
        if screen_rect is None:
            screen = getattr(self.host, "screen", None)
            if screen is not None:
                screen_rect = screen.get_rect()
        if screen_rect is None:
            app = getattr(self.host, "app")
            screen_rect = getattr(app, "screen").get_rect()

        panel = getattr(getattr(self.host, "app"), "add")(
            TaskPanelControl(
                str(control_id),
                Rect(
                    0,
                    int(screen_rect.height) - int(height),
                    int(screen_rect.width),
                    int(height),
                ),
                auto_hide=bool(auto_hide),
                hidden_peek_pixels=int(hidden_peek_pixels),
                animation_step_px=int(animation_step_px),
                dock_bottom=bool(dock_bottom),
            ),
            scene_name=key,
        )
        self._task_panels[key] = panel
        return panel

    def register_scene_task_panel(self, scene_name: str, panel: object) -> None:
        self._task_panels[str(scene_name)] = panel

    def get_scene_task_panel(self, scene_name: str) -> object | None:
        return self._task_panels.get(str(scene_name))


@dataclass(frozen=True)
class SceneSetupSpec:
    """Declarative scene bootstrap settings for demo or app hosts."""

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


def apply_scene_setup_specs(
    app: GuiApplication,
    scene_specs: Iterable[SceneSetupSpec],
    *,
    scene_transitions: SceneTransitionManager | None = None,
) -> str | None:
    """Create scenes from specs and apply transition/tiling defaults in one pass."""
    initial_scene_name: str | None = None
    ordered_specs = list(scene_specs)

    for spec in ordered_specs:
        app.create_scene(str(spec.name), pretty_name=spec.pretty_name)

        app.configure_window_tiling(
            gap=spec.tiling_gap,
            padding=spec.tiling_padding,
            avoid_task_panel=spec.tiling_avoid_task_panel,
            relayout=bool(spec.tiling_relayout),
            scene_name=str(spec.name),
        )
        app.set_window_tiling_enabled(
            bool(spec.tiling_enabled),
            relayout=bool(spec.tiling_relayout),
            scene_name=str(spec.name),
        )

        if scene_transitions is not None and spec.transition_style is not None:
            scene_transitions.set_style(
                str(spec.name),
                spec.transition_style,
                duration=spec.transition_duration,
            )

        if spec.make_initial:
            initial_scene_name = str(spec.name)

    if initial_scene_name is None and ordered_specs:
        initial_scene_name = str(ordered_specs[0].name)
    if initial_scene_name is not None:
        app.switch_scene(initial_scene_name)
    return initial_scene_name


def _resolve_feature_window_size(
    host: object, size: tuple[int, int], virtual_resolution: tuple[int, int] | None
) -> tuple[int, int]:
    """Resolve a feature window's virtual authoring size to physical pixels.

    When the window declares its own reference resolution, resolve through that
    reference's calibration against the live display geometry; otherwise the
    host/session profile governs (the inherited behavior).
    """
    if virtual_resolution is not None:
        host_vr = getattr(host, "virtual_resolution", None)
        if host_vr is not None:
            profile = VirtualResolution.for_display(host_vr.display_size, virtual_resolution)
            return profile.virtual_to_physical_size(size)
    return resolve_virtual_size(host, size)


def create_anchored_feature_window(
    host: object,
    *,
    window_control_cls: type[WindowControl],
    control_id: str,
    title: str,
    size: tuple[int, int],
    anchor: str,
    margin: tuple[int, int],
    title_font_role: str | None = None,
    use_frame_backdrop: bool = True,
    titlebar_controls: dict | object | None = None,
    virtual_resolution: tuple[int, int] | None = None,
) -> WindowControl:
    """Create and attach a window anchored by layout.anchored to the host root."""
    # Only pass size to WindowControl; position is managed by tiler/layout, not constructor.
    # ``size`` is authored in virtual-resolution space; resolve it to physical pixels.
    # A window that declares its own reference resolves through that reference's
    # calibration; one that declares nothing uses the host/session profile.
    resolved_size = _resolve_feature_window_size(host, size, virtual_resolution)
    kwargs: dict[str, Any] = {
        "use_frame_backdrop": bool(use_frame_backdrop),
    }
    if title_font_role is not None:
        resolved_title_role = str(title_font_role).strip()
        if resolved_title_role:
            kwargs["title_font_role"] = resolved_title_role
    if titlebar_controls is not None:
        kwargs["titlebar_controls"] = (
            FeatureWindowPresentationModel._normalize_titlebar_controls(titlebar_controls)
        )
    window = window_control_cls(
        str(control_id),
        resolved_size,
        str(title),
        **kwargs,
    )
    root = getattr(host, "root")
    getattr(root, "add")(window)
    return window


def add_window_menu_strip(
    window: UiNode,
    host: object,
    *,
    control_id: str,
    scene_name: str,
    on_minimize: Callable[[], None],
    scenes_shown: bool = False,
    windows_shown: bool = False,
    scene_menu_label: str = "Scene",
    window_menu_label: str = "Window",
    scene_menu_insert_index: int = 0,
    window_menu_insert_index: int = 1,
    scene_menu_mode: str = "add_all",
    scene_menu_opt_in_scene_names: Sequence[str] = (),
    scene_menu_include_current_scene: bool = False,
    scene_items_provider: Callable[[], list[ContextMenuItem]] | None = None,
    window_items_provider: Callable[[], list[ContextMenuItem]] | None = None,
    static_entries: Sequence[MenuEntry] = (),
) -> UiNode:
    """Attach a MenuStripControl to a window using standard scene fallback wiring."""
    entries = list(static_entries) if static_entries else minimize_window_menu_entries(on_minimize)
    # Window presentation is optional; when available, enables window opt-in filtering
    window_presentation = getattr(host, "window_presentation", None)
    return getattr(window, "add")(
        MenuStripControl(
            str(control_id),
            entries,
            app=getattr(host, "app"),
            scene_name=str(scene_name),
            scene_menu=SceneMenuOptions(
                label=str(scene_menu_label),
                insert_index=int(scene_menu_insert_index),
                mode=str(scene_menu_mode),
                opt_in_scene_names=tuple(scene_menu_opt_in_scene_names),
                include_current_scene=bool(scene_menu_include_current_scene),
                shown=bool(scenes_shown),
            ),
            window_menu=WindowMenuOptions(
                label=str(window_menu_label),
                insert_index=int(window_menu_insert_index),
                shown=bool(windows_shown),
            ),
            scene_items_provider=scene_items_provider,
            window_items_provider=window_items_provider,
            on_scene_selected=resolve_scene_selection_callback(host),
            window_presentation=window_presentation,
        )
    )
