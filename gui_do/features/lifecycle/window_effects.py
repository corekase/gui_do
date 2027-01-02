"""Window effects configuration and window/toggle visibility synchronization seam."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ...app.error_handling import logical_error
from ...controls.chrome.menu_bar_control import ContextMenuItem, MenuEntry

if TYPE_CHECKING:
    from collections.abc import Callable

    from typing import Any

    from ...controls.base.ui_node import UiNode

    from .presentation import FeatureWindowBinding

def minimize_window_menu_entries(
    on_minimize: Callable[[], None],
    *,
    menu_label: str = "WIndow",
    item_label: str = "Minimize",
) -> list[MenuEntry]:
    """Return a standard minimize-only menu entry list for MenuStripControl."""
    return [
        MenuEntry(
            str(menu_label),
            [
                ContextMenuItem(str(item_label), action=on_minimize),
            ],
        )
    ]


def _default_window_effects() -> dict[str, bool]:
    return {
        "shear_enabled": True,
        "hide_show_enabled": False,
        "grow_shrink_enabled": False,
    }


@dataclass(frozen=True)
class WindowEffectsSpec:
    """Declarative per-window visual effects configuration."""

    shear_enabled: bool = True
    hide_show_enabled: bool = False
    grow_shrink_enabled: bool = False


def normalize_window_effects_spec(
    window_effects: WindowEffectsSpec | Mapping[str, bool] | None,
    *,
    operation: str,
) -> dict[str, bool]:
    defaults = _default_window_effects()
    if window_effects is None:
        raw: dict[str, Any] = {}
    elif isinstance(window_effects, Mapping):
        raw = dict(window_effects)
    else:
        raw = {
            "shear_enabled": getattr(window_effects, "shear_enabled", None),
            "hide_show_enabled": getattr(window_effects, "hide_show_enabled", None),
            "grow_shrink_enabled": getattr(window_effects, "grow_shrink_enabled", None),
        }

    normalized = {
        "shear_enabled": (
            defaults["shear_enabled"]
            if raw.get("shear_enabled") is None
            else bool(raw.get("shear_enabled"))
        ),
        "hide_show_enabled": (
            defaults["hide_show_enabled"]
            if raw.get("hide_show_enabled") is None
            else bool(raw.get("hide_show_enabled"))
        ),
        "grow_shrink_enabled": (
            defaults["grow_shrink_enabled"]
            if raw.get("grow_shrink_enabled") is None
            else bool(raw.get("grow_shrink_enabled"))
        ),
    }
    if normalized["hide_show_enabled"] and normalized["grow_shrink_enabled"]:
        raise logical_error(
            "window visibility transition must enable at most one of "
            "hide_show_enabled or grow_shrink_enabled",
            subsystem="gui.features",
            operation=str(operation),
            details={"window_effects": normalized},
            source_skip_frames=1,
        )
    return normalized


def set_window_visible_state(
    window: object,
    visible: bool,
    *,
    toggle: object = None,
    from_toggle: bool = False,
    # Callable[..., None]: the app's tile_windows accepts visibility kwargs
    # (newly_visible/raised_windows/as_visibility_event/force); the call sites
    # below fall back to a zero-arg call on TypeError for signature variance.
    tile_windows: Callable[..., None] | None = None,
    host: object = None,
    host_setter_name: str | None = None,
    app: object = None,
    binding: FeatureWindowBinding | None = None,
    focus_on_open: bool = True,
) -> None:
    """Apply canonical window/toggle visibility synchronization used by demo hosts.

    A user-driven open (task bar button, window menu, command palette) also applies the
    top-snap focus action, so an opened window lands in the top-centre row. Startup
    visibility syncs pass ``focus_on_open=False`` and are left where the layout puts them.

    Calls the host setter if provided.
    """
    is_visible = bool(visible)
    was_visible = bool(window is not None and getattr(window, "visible", False))
    becoming_visible = bool(window is not None and is_visible and not was_visible)
    if app is None and host is not None:
        app = getattr(host, "app", None)
    if tile_windows is None and app is not None:
        app_tile_windows = getattr(app, "tile_windows", None)
        if callable(app_tile_windows):
            tile_windows = app_tile_windows

    def _center_single_window_without_tiling() -> bool:
        if app is None or window is None:
            return False

        window_tiling = getattr(app, "window_tiling", None)
        center_windows = getattr(window_tiling, "center_windows", None)
        if callable(center_windows):
            try:
                center_windows((window,))
                return True
            except Exception:
                return False

        surface = getattr(app, "surface", None)
        get_rect = getattr(surface, "get_rect", None)
        move_by = getattr(window, "move_by", None)
        if get_rect is None or move_by is None or not callable(get_rect) or not callable(move_by):
            return False
        try:
            bounds = get_rect()
            current = getattr(window, "rect", None)
            if current is None:
                return False
            target_x = int(bounds.centerx - (int(current.width) // 2))
            target_y = int(bounds.centery - (int(current.height) // 2))
            dx = int(target_x - int(current.x))
            dy = int(target_y - int(current.y))
            if dx != 0 or dy != 0:
                move_by(dx, dy)
            return True
        except Exception:
            return False

    def _cancel_window_tiling_motion() -> None:
        if window is None:
            return None
        setattr(window, "_window_tiling_animating", False)
        # Clear any size-tween state along with the cancelled tag so a later
        # solve does not believe a zoom animation is still running.
        setattr(window, "_window_zoom_animating", False)
        setattr(window, "_window_zoom_animation_reference", None)
        setattr(window, "_window_zoom_animation_target", None)
        setattr(window, "_window_zoom_warm_at", None)
        setattr(window, "_window_tiling_animation_deadline", None)
        if app is None:
            return None
        tweens = getattr(app, "tweens", None)
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if not callable(cancel_for_tag):
            return None
        try:
            cancel_for_tag(f"window_tiling:{id(window)}")
        except Exception:
            return None

    window_effects = normalize_window_effects_spec(
        getattr(window, "window_effects", None),
        operation="set_window_visible_state",
    ) if window is not None else _default_window_effects()
    use_transition = bool(
        window is not None
        and (window_effects["hide_show_enabled"] or window_effects["grow_shrink_enabled"])
        and hasattr(window, "begin_visibility_transition")
    )
    if (
        use_transition
        and window is not None
        and hasattr(window, "ensure_visibility_transition_controller")
    ):
        getattr(window, "ensure_visibility_transition_controller")()
    if becoming_visible and window is not None and app is not None:
        ensure_chrome_layout = getattr(window, "ensure_chrome_layout", None)
        theme = getattr(app, "theme", None)
        if callable(ensure_chrome_layout) and theme is not None:
            try:
                ensure_chrome_layout(theme)
            except Exception:
                pass
    if window is not None and is_visible != was_visible:
        _cancel_window_tiling_motion()
    if becoming_visible:
        raise_window = getattr(app, "raise_window", None) if app is not None else None
        if callable(raise_window):
            raise_window(window, relayout=False)
        else:
            raise_window_in_parent(window)
    elif window is not None and was_visible and not is_visible:
        lower_window_in_parent(window)
    if window is not None and is_visible:
        setattr(window, "visible", True)
    if not from_toggle and toggle is not None and hasattr(toggle, "pushed"):
        setattr(toggle, "pushed", is_visible)
    layout_enabled = True
    if app is not None:
        is_window_layout_enabled = getattr(app, "is_window_layout_enabled", None)
        if not callable(is_window_layout_enabled):
            is_window_layout_enabled = getattr(app, "is_window_tiling_enabled", None)
        if callable(is_window_layout_enabled):
            try:
                layout_enabled = bool(is_window_layout_enabled())
            except Exception:
                layout_enabled = True

    if tile_windows is not None and layout_enabled:
        if is_visible and window is not None:
            try:
                if becoming_visible:
                    tile_windows(
                        newly_visible=(window,),
                        raised_windows=(window,),
                        as_visibility_event=True,
                    )
                else:
                    tile_windows(
                        newly_visible=(window,),
                        as_visibility_event=True,
                    )
            except TypeError:
                tile_windows()
        else:
            if window is not None:
                setattr(window, "visible", False)
            try:
                tile_windows(as_visibility_event=True, force=True)
            except TypeError:
                tile_windows()
    elif window is not None:
        setattr(window, "visible", is_visible)

    # Opening a window places it by the row rules like any other arrival: it joins the row its
    # body belongs to, or opens one. There is no snap-to-top action on open.

    if use_transition and window is not None:
        getattr(window, "begin_visibility_transition")(is_visible, app=app, binding=binding)
    elif window is not None:
        setattr(window, "visible", is_visible)

    # Call host setter if provided
    if host is not None and host_setter_name:
        setter = getattr(host, host_setter_name, None)
        if callable(setter):
            setter(is_visible)


def raise_window_in_parent(window: object) -> bool:
    if window is None:
        return False
    parent = getattr(window, "parent", None)
    raise_window = getattr(parent, "_raise_window", None)
    if not callable(raise_window):
        return False
    raise_window(window)
    return True


def lower_window_in_parent(window: object) -> bool:
    if window is None:
        return False
    parent = getattr(window, "parent", None)
    lower_window = getattr(parent, "_lower_window", None)
    if not callable(lower_window):
        return False
    lower_window(window)
    return True


def toggle_window_visibility(
    window: UiNode | None,
    *,
    host: object | None = None,
    host_setter_name: str | None = None,
    host_toggle_attr_name: str | None = None,
) -> bool:
    """Toggle a window and sync host toggles using either host setter or toggle attr."""
    next_visible = not bool(window is not None and window.visible)
    if window is not None:
        window.visible = next_visible

    if host is None:
        return next_visible

    if host_setter_name:
        setter = getattr(host, host_setter_name, None)
        if callable(setter):
            setter(next_visible)
            return next_visible

    if host_toggle_attr_name:
        toggle = getattr(host, host_toggle_attr_name, None)
        if toggle is not None and hasattr(toggle, "pushed"):
            toggle.pushed = next_visible

    return next_visible
