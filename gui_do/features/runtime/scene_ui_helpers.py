"""Scene UI assembly helpers: menus, palette bindings, tooltips, hotkeys,
overlays, and window control placement.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
import inspect
from typing import TYPE_CHECKING, cast

import pygame
from pygame import Rect

from ...controls.chrome.menu_bar_control import (
    MenuEntry,
    MenuStripControl,
    SceneMenuOptions,
    WindowMenuOptions,
)
from ...controls.chrome.window_control import WindowControl
from ...controls.display.label_control import LabelControl
from ...controls.input.button_control import ButtonControl
from ...app.virtual_resolution import (
    resolve_virtual_metric,
    resolve_virtual_offset,
    resolve_virtual_point,
    resolve_virtual_size,
)
from ..lifecycle.presentation import resolve_scene_selection_callback
from .spec_models import (
    ActionHotkeySpec,
    AutoSizedStyledLabelSpec,
    ControlKeyBindingSpec,
    GlobalPointerActionSpec,
    MenuStripSpec,
    SceneCommandPaletteSpec,
    TooltipBindingSpec,
)

if TYPE_CHECKING:
    from ...actions.action_manager import ActionManager
    from ...actions.action_registry import ActionRegistry
    from ...app.gui_application import GuiApplication
    from ...controls.base.ui_node import UiNode
    from ...controls.composite.panel_control import PanelControl
    from ...overlays.command_palette_manager import CommandPaletteManager
    from ...overlays.shortcut_help_overlay import ShortcutHelpOverlay
    from ...overlays.tooltip_manager import TooltipManager


def build_tools_menu_entries(
    host: object, *, exclude_labels: Iterable[str] = ()
) -> list[MenuEntry]:
    """Build the optional Tools menu entry from the host action registry."""
    action_registry = getattr(host, "action_registry", None)
    if action_registry is None:
        return []
    excluded = {str(label) for label in exclude_labels}
    tools_items = [
        item
        for item in action_registry.context_menu_items(category="Tools")
        if item.label not in excluded
    ]
    if not tools_items:
        return []
    return [MenuEntry("Tools", tools_items)]


def add_standard_menu_strip(
    container: PanelControl,
    host: object,
    *,
    control_id: str,
    scene_name: str,
    scenes_shown: bool = True,
    windows_shown: bool = True,
    tools_exclude_labels: Sequence[str] = (),
    on_window_toggled: Callable[[object, bool], object] | None = None,
    scene_menu_label: str = "Scene",
    window_menu_label: str = "Window",
    scene_menu_insert_index: int = 0,
    window_menu_insert_index: int = 1,
    scene_menu_mode: str = "add_all",
    scene_menu_opt_in_scene_names: Sequence[str] = (),
    scene_menu_include_current_scene: bool = False,
) -> UiNode:
    """Attach a standardized MenuStripControl with optional Scene/Window sections."""
    return add_menu_strip_from_spec(
        container,
        host,
        MenuStripSpec(
            control_id=str(control_id),
            scene_name=str(scene_name),
            scenes_shown=bool(scenes_shown),
            windows_shown=bool(windows_shown),
            scene_menu_label=str(scene_menu_label),
            window_menu_label=str(window_menu_label),
            scene_menu_insert_index=int(scene_menu_insert_index),
            window_menu_insert_index=int(window_menu_insert_index),
            scene_menu_mode=str(scene_menu_mode),
            scene_menu_opt_in_scene_names=tuple(scene_menu_opt_in_scene_names),
            scene_menu_include_current_scene=bool(scene_menu_include_current_scene),
            tools_exclude_labels=tuple(tools_exclude_labels),
            on_window_toggled=on_window_toggled,
        ),
    )


def add_menu_strip_from_spec(container: PanelControl, host: object, spec: MenuStripSpec) -> UiNode:
    """Attach a MenuStripControl from a declarative menu-strip spec."""
    static_entries = list(spec.static_entries)
    static_entries.extend(
        build_tools_menu_entries(
            host,
            exclude_labels=tuple(spec.tools_exclude_labels),
        )
    )

    # Window presentation is optional; when available, enables window opt-in filtering
    window_presentation = getattr(host, "window_presentation", None)

    menu_strip = container.add(
        MenuStripControl(
            str(spec.control_id),
            static_entries,
            app=getattr(host, "app"),
            scene_name=str(spec.scene_name),
            scene_menu=SceneMenuOptions(
                label=str(spec.scene_menu_label),
                insert_index=int(spec.scene_menu_insert_index),
                mode=str(spec.scene_menu_mode),
                opt_in_scene_names=tuple(spec.scene_menu_opt_in_scene_names),
                include_current_scene=bool(spec.scene_menu_include_current_scene),
                shown=bool(spec.scenes_shown),
            ),
            window_menu=WindowMenuOptions(
                label=str(spec.window_menu_label),
                insert_index=int(spec.window_menu_insert_index),
                shown=bool(spec.windows_shown),
            ),
            on_scene_selected=resolve_scene_selection_callback(host),
            on_window_toggled=spec.on_window_toggled,
            window_presentation=window_presentation,
        )
    )
    menu_strip.set_tab_index(int(spec.tab_index))
    menu_strip.set_accessibility(
        role=str(spec.accessibility_role), label=str(spec.accessibility_label)
    )
    return menu_strip


def _resolve_pointer_activation_pos(event: object, app: object) -> tuple[int, int] | None:
    pos = getattr(event, "pos", None)
    if isinstance(pos, tuple) and len(pos) == 2:
        return (int(pos[0]), int(pos[1]))
    logical_pointer_pos = getattr(app, "logical_pointer_pos", None)
    if isinstance(logical_pointer_pos, tuple) and len(logical_pointer_pos) == 2:
        return (int(logical_pointer_pos[0]), int(logical_pointer_pos[1]))
    return None


def _palette_middle_click_closes(event: object, palette_manager: object, app: object) -> bool:
    """True when a middle-click outside the open palette should close it."""
    if not bool(getattr(palette_manager, "is_open", False)):
        return False
    middle_check = getattr(event, "is_mouse_down", None)
    if not callable(middle_check):
        return False
    try:
        if not bool(middle_check(2)):
            return False
    except Exception:
        return False
    pos = _resolve_pointer_activation_pos(event, app)
    if pos is None:
        return False
    contains = getattr(palette_manager, "contains_point", None)
    return not (callable(contains) and bool(contains(pos)))


def setup_scene_command_palette_bindings(
    app: GuiApplication, palette_manager: CommandPaletteManager, spec: SceneCommandPaletteSpec
) -> None:
    """Register command palette toggle/action binds from one scene-level spec.

    Toggle bind: toggles the overall palette visibility.
    Action bind: consumes the event and, when palette is open, activates the
    entry under pointer while keeping the palette open.
    """
    app_actions = getattr(app, "actions", None)
    if app_actions is None:
        return

    toggle_action_name = str(spec.toggle.action_name)
    if not app_actions.has_action(toggle_action_name):
        def _toggle(_event: object) -> bool:
            if palette_manager.is_open:
                palette_manager.hide()
            else:
                palette_manager.show(app)
            return True

        app_actions.register_action(toggle_action_name, _toggle)

    if spec.toggle.key is not None:
        app_actions.bind_global_key(int(spec.toggle.key), toggle_action_name, scene=spec.scene_name)
    if spec.toggle.pointer_button is not None and hasattr(
        app_actions, "bind_global_pointer_button"
    ):
        app_actions.bind_global_pointer_button(
            int(spec.toggle.pointer_button), toggle_action_name, scene=spec.scene_name
        )

    action_action_name = str(spec.action.action_name)
    if not app_actions.has_action(action_action_name):
        def _action(event: object) -> bool:
            # Show palette if not already open, and stop—next action will activate entry
            if not palette_manager.is_open:
                palette_manager.show(app)
                return True
            # A middle-click outside the palette closes it; a click inside keeps
            # the existing pointer-entry activation behavior.
            if _palette_middle_click_closes(event, palette_manager, app):
                palette_manager.hide()
                return True
            # Activate the pointer-targeted entry while preserving open palette state.
            pos = _resolve_pointer_activation_pos(event, app)
            if pos is not None:
                palette_manager.try_activate_action_at(pos, suppress_followup_select=False)
            return True

        app_actions.register_action(action_action_name, _action)

    if spec.action.key is not None:
        app_actions.bind_global_key(int(spec.action.key), action_action_name, scene=spec.scene_name)
    if spec.action.pointer_button is not None and hasattr(
        app_actions, "bind_global_pointer_button"
    ):
        app_actions.bind_global_pointer_button(
            int(spec.action.pointer_button), action_action_name, scene=spec.scene_name
        )


def register_tooltip_specs(
    tooltip_manager: TooltipManager, specs: Iterable[tuple[object, object]]
) -> None:
    """Register a sequence of tooltip specs as (control, message) pairs."""
    for control, message in specs:
        tooltip_manager.register(control, str(message))


def register_tooltip_attr_specs(
    target: object,
    tooltip_manager: TooltipManager,
    specs: Sequence[TooltipBindingSpec],
) -> None:
    """Register tooltips from declarative attribute-based binding specs."""
    for spec in specs:
        control = getattr(target, str(spec.control_attr), None)
        if control is None:
            continue
        tooltip_manager.register(control, str(spec.message))


def _invoke_action_hotkey_handler(
    handler: Callable[..., object] | None,
    *,
    event: object,
    feature: object | None = None,
    host: object | None = None,
) -> object:
    """Invoke an action-hotkey handler with compatible arity.

    Supported handler signatures:
    - handler(event)
    - handler(feature, event)
    - handler(feature, host, event)
    - any callable accepting varargs
    """
    if handler is None:
        return False

    try:
        signature = inspect.signature(handler)
    except (TypeError, ValueError):
        return handler(event)

    parameters = tuple(signature.parameters.values())
    if any(parameter.kind is inspect.Parameter.VAR_POSITIONAL for parameter in parameters):
        return handler(feature, host, event)

    positional = [
        parameter
        for parameter in parameters
        if parameter.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
    ]
    argc = len(positional)
    if argc <= 1:
        return handler(event)
    if argc == 2:
        return handler(feature, event)
    return handler(feature, host, event)


def register_action_hotkeys(
    app_actions: ActionManager | None,
    specs: Sequence[ActionHotkeySpec],
    *,
    feature: object | None = None,
    host: object | None = None,
) -> None:
    """Register multiple actions and optional key bindings from declarative specs."""
    if app_actions is None:
        return
    for spec in specs:
        action_name = str(spec.action_name)
        required_mod = None if spec.mod is None else int(spec.mod)
        needs_context_wrap = (feature is not None) or (host is not None)

        # If handler is omitted, bind the key to an already-registered action
        # (e.g. built-in actions) without overriding it.
        if spec.handler is not None:
            # Preserve legacy identity semantics when no wrapper behavior is needed.
            # Modifier checks are handled by ActionManager binding matching.
            if not needs_context_wrap:
                app_actions.register_action(action_name, spec.handler)
            else:
                def _make_handler(raw_handler: Callable[..., object]) -> Callable[[object], bool]:
                    def _handler(event: object) -> bool:
                        return bool(
                            _invoke_action_hotkey_handler(
                                raw_handler,
                                event=event,
                                feature=feature,
                                host=host,
                            )
                        )

                    return _handler

                app_actions.register_action(action_name, _make_handler(spec.handler))
        if spec.key is None:
            continue
        if bool(spec.global_key) and hasattr(app_actions, "bind_global_key"):
            if spec.scene_name is None:
                if required_mod is None:
                    app_actions.bind_global_key(int(spec.key), action_name)
                else:
                    app_actions.bind_global_key(int(spec.key), action_name, mod=int(required_mod))
            else:
                if required_mod is None:
                    app_actions.bind_global_key(
                        int(spec.key), action_name, scene=str(spec.scene_name)
                    )
                else:
                    app_actions.bind_global_key(
                        int(spec.key),
                        action_name,
                        scene=str(spec.scene_name),
                        mod=int(required_mod),
                    )
            continue
        if spec.scene_name is None:
            if required_mod is None:
                app_actions.bind_key(int(spec.key), action_name)
            else:
                app_actions.bind_key(int(spec.key), action_name, mod=int(required_mod))
        else:
            if required_mod is None:
                app_actions.bind_key(int(spec.key), action_name, scene=str(spec.scene_name))
            else:
                app_actions.bind_key(
                    int(spec.key),
                    action_name,
                    scene=str(spec.scene_name),
                    mod=int(required_mod),
                )


def register_global_pointer_actions(
    app_actions: ActionManager | None, specs: Sequence[GlobalPointerActionSpec]
) -> None:
    """Register declarative global pointer-button bindings."""
    if app_actions is None:
        return
    bind_global_pointer = getattr(app_actions, "bind_global_pointer_button", None)
    if not callable(bind_global_pointer):
        return
    for spec in specs:
        action_name = str(spec.action_name)
        button = int(spec.button)
        if spec.scene_name is None:
            bind_global_pointer(button, action_name)
        else:
            bind_global_pointer(button, action_name, scene=str(spec.scene_name))


def bind_palette_window_action_bind(
    host: object, app_actions: ActionManager | None, *, action_name: str = "command_palette_action"
) -> None:
    """Register an action bind that activates entries in an open palette.

    The event is consumed in all cases; if the palette is closed or pointer is not
    over an entry, no side effect is applied.
    """
    if app_actions is None:
        return
    palette_manager = getattr(host, "_palette_manager", None)
    if palette_manager is None:
        return
    app = getattr(host, "app", None)
    if app is None:
        return

    def _handler(event: object) -> bool:
        if not palette_manager.is_open:
            return True
        if _palette_middle_click_closes(event, palette_manager, app):
            palette_manager.hide()
            return True
        pos = _resolve_pointer_activation_pos(event, app)
        if pos is not None:
            palette_manager.try_activate_action_at(pos, suppress_followup_select=False)
        return True

    app_actions.register_action(action_name, _handler)


def register_control_key_bindings(
    feature: object, app_actions: ActionManager | None, specs: Sequence[ControlKeyBindingSpec]
) -> None:
    """Register declarative key-to-control bindings from ControlKeyBindingSpec entries.

    Each spec resolves ``control_attr`` on *feature* at registration time and binds
    the key to the control's activation path (_invoke_click).  This covers buttons
    (on_click) and toggles (_commit_toggle) with no handler lambda required.
    """
    if app_actions is None:
        return
    for spec in specs:
        control = getattr(feature, str(spec.control_attr), None)
        if control is None:
            continue
        action_name = str(spec.action_name) if spec.action_name else f"_ctrl_{spec.control_attr}"
        def _make_handler(c: object) -> Callable[[object], bool]:
            def _handler(_e: object) -> bool:
                invoke = getattr(c, "_invoke_click", None)
                if callable(invoke):
                    invoke()
                return True
            return _handler
        app_actions.register_action(action_name, _make_handler(control))
        if spec.scene_name is None:
            app_actions.bind_key(int(spec.key), action_name)
        else:
            app_actions.bind_key(int(spec.key), action_name, scene=str(spec.scene_name))


def create_auto_sized_styled_label(
    host: object, spec: AutoSizedStyledLabelSpec, *, scene_name: str | None = None
) -> LabelControl:
    """Create a styled label and auto-size it from the per-scene font manager."""
    # Label placement and sizing are authored in virtual-resolution space.
    app = getattr(host, "app")
    left, top = resolve_virtual_point(host, (spec.left, spec.top))
    fallback_w, fallback_h = resolve_virtual_size(host, spec.fallback_size)
    label = app.style_label(
        LabelControl(
            str(spec.control_id),
            Rect(left, top, fallback_w, fallback_h),
            str(spec.text),
        ),
        # The label's font_size channel is design-valued; its draw resolves
        # it exactly once. Pre-resolving here doubled the title at 4K.
        size=int(spec.style_size),
    )
    active_scene = (
        str(scene_name)
        if scene_name is not None
        else str(getattr(app, "active_scene_name", ""))
    )
    scene_runtimes = getattr(app, "_scenes", None)
    scene_runtime = scene_runtimes.get(active_scene) if isinstance(scene_runtimes, dict) else None
    scene_font_manager = getattr(getattr(scene_runtime, "theme", None), "fonts", None)
    if scene_font_manager is not None and scene_font_manager.has_role(label.font_role):
        # font_instance renders an explicit size verbatim, so measure at the
        # resolved size the draw will use.
        font = scene_font_manager.font_instance(
            label.font_role, size=resolve_virtual_metric(host, label.font_size)
        )
        label.rect.size = font.text_surface_size(label.text)
    return label


def centered_overlay_rect(
    surface: pygame.Surface,
    *,
    width: int,
    height: int,
    offset_x: int = 0,
    offset_y: int = 0,
) -> Rect:
    """Return a centered overlay rect on *surface* with optional pixel offsets."""
    w = max(1, int(width))
    h = max(1, int(height))
    return Rect(
        max(0, (int(surface.get_width()) // 2) - (w // 2) + int(offset_x)),
        max(0, (int(surface.get_height()) // 2) - (h // 2) + int(offset_y)),
        w,
        h,
    )


def create_shortcut_help_overlay(
    app: GuiApplication,
    *,
    action_registry: ActionRegistry | None = None,
    width: int = 600,
    height: int = 440,
    offset_x: int = 0,
    offset_y: int = 0,
    manual_shortcut_lines: Sequence[str] = (),
    manual_section_title: str = "Keyboard",
    prepend_manual_shortcuts: bool = False,
    manual_shortcuts_only: bool = False,
    exclude_section_titles: Sequence[str] = (),
    exclude_entry_labels: Sequence[str] = (),
) -> ShortcutHelpOverlay:
    """Create a ShortcutHelpOverlay centered on the app surface."""
    from ...overlays.shortcut_help_overlay import ShortcutHelpOverlay

    # Overlay geometry is authored in virtual-resolution space.
    overlay_rect = centered_overlay_rect(
        app.surface,
        width=resolve_virtual_metric(app, width),
        height=resolve_virtual_metric(app, height),
        offset_x=resolve_virtual_offset(app, offset_x),
        offset_y=resolve_virtual_offset(app, offset_y),
    )
    return ShortcutHelpOverlay(
        app.overlay,
        app=app,
        action_registry=action_registry,
        overlay_rect=overlay_rect,
        manual_shortcut_lines=tuple(manual_shortcut_lines),
        manual_section_title=str(manual_section_title),
        prepend_manual_shortcuts=bool(prepend_manual_shortcuts),
        manual_shortcuts_only=bool(manual_shortcuts_only),
        exclude_section_titles=tuple(exclude_section_titles),
        exclude_entry_labels=tuple(exclude_entry_labels),
    )


def bind_task_panel_focus_toggle(
    app_actions: ActionManager,
    app: GuiApplication,
    *,
    action_name: str,
    scene_name: str,
    key: int,
) -> None:
    """Register and bind the standard task-panel focus toggle action.

    Encapsulates the repeated pattern of registering a focus-toggle action and
    binding it as a global-first key per scene::

        bind_task_panel_focus_toggle(
            host.app.actions, host.app,
            action_name="toggle_task_panel_focus",
            scene_name="main",
            key=pygame.K_F1,
        )

    The key is bound through ``ActionManager.bind_global_key`` so it always
    routes first, even when an active window or focused control would otherwise
    consume key input.
    """
    def _toggle(_event: object) -> bool:
        overlay = getattr(app, "overlay", None)
        has_overlay = getattr(overlay, "has_overlay", None)
        if callable(has_overlay) and has_overlay("__command_palette__"):
            return True
        task_panel_focus = getattr(app, "task_panel_focus", None)
        return bool(task_panel_focus is not None and task_panel_focus.toggle(app.scene, app))

    app_actions.register_action(str(action_name), _toggle)
    app_actions.bind_global_key(key, str(action_name), scene=str(scene_name))


def add_window_control(window: WindowControl, controls: list[UiNode], control: UiNode) -> UiNode:
    """Add a control to a window and append it to the caller's control list."""
    added = window.add(control)
    controls.append(added)
    return added


def add_window_label(
    window: WindowControl,
    controls: list[UiNode],
    control_id: str,
    rect: Rect,
    text: str,
    *,
    align: str = "left",
) -> UiNode:
    """Create a label control, add it to a window, and track it in controls."""
    return add_window_control(
        window,
        controls,
        LabelControl(str(control_id), Rect(rect), str(text), align=str(align)),
    )


def add_window_button(
    window: WindowControl,
    controls: list[UiNode],
    control_id: str,
    rect: Rect,
    text: str,
    on_click: Callable[[], None] | None,
    *,
    style: str | None = None,
) -> UiNode:
    """Create a button control, add it to a window, and track it in controls."""
    kwargs: dict[str, str] = {}
    if style is not None:
        kwargs["style"] = style
    return add_window_control(
        window,
        controls,
        ButtonControl(str(control_id), Rect(rect), str(text), on_click, **kwargs),
    )


def add_window_button_row(
    window: WindowControl,
    controls: list[UiNode],
    *,
    x: int,
    y: int,
    width: int,
    height: int,
    gap: int,
    specs: Sequence[
        tuple[str, str, Callable[[], None] | None]
        | tuple[str, str, Callable[[], None] | None, str]
    ],
) -> tuple[UiNode, ...]:
    """Add a horizontal row of buttons from (id, label, callback[, style]) specs."""
    buttons: list[UiNode] = []
    left = int(x)
    style: str | None
    for spec in specs:
        if len(spec) == 3:
            control_id, label, on_click = cast(tuple[str, str, Callable[[], None] | None], spec)
            style = None
        elif len(spec) == 4:
            control_id, label, on_click, style = cast(
                tuple[str, str, Callable[[], None] | None, str], spec
            )
        else:
            raise ValueError("Button row spec must have 3 or 4 values")
        button = add_window_button(
            window,
            controls,
            str(control_id),
            Rect(left, int(y), int(width), int(height)),
            str(label),
            on_click,
            style=style,
        )
        buttons.append(button)
        left += int(width) + int(gap)
    return tuple(buttons)
