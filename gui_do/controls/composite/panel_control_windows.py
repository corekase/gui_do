"""Panel control window-management mixin: window hit-testing, titlebar
control dispatch, active-window state, visibility/enabled hooks and z-order
management.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, cast

from pygame import Rect

from ...events.gui_event import EventType

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from typing import TypeGuard

    from ...app.gui_application import GuiApplication
    from ...events.gui_event import GuiEvent
    from ...theme.color_theme import Theme
    from ..base.ui_node import UiNode
    from ..chrome.window_control import WindowControl


class _PanelControlWindowsMixin:
    """Window hit-testing, activation and visibility management
    (mixin for PanelControl)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # PanelControl owns the runtime attributes.
        children: list[UiNode]
        _active_window: UiNode | None
        _pending_capture_release_owner_id: str | None
        _drag_window: WindowControl | None
        _drag_last_pos: tuple[int, int] | None
        _drag_offset: tuple[int, int] | None
        _drag_blocked_last: bool

    def _is_window_like(self, child: UiNode) -> TypeGuard[WindowControl]:
        return child.is_window()

    def _set_window_active_state(self, window: UiNode, is_active: bool) -> None:
        window.set_active(bool(is_active))
        if is_active:
            self._active_window = window
        elif self._active_window is window:
            self._active_window = None

    def _top_window_at(self, pos: tuple[int, int]) -> UiNode | None:
        for child in reversed(self.children):
            if child.visible and child.enabled and self._is_window_click_target(child, pos):
                return child
        return None

    def _top_task_panel_at(self, pos: tuple[int, int]) -> UiNode | None:
        for child in reversed(self.children):
            if not (child.visible and child.enabled and child.is_task_panel()):
                continue
            blocks_pointer_at = getattr(child, "blocks_pointer_at", None)
            if callable(blocks_pointer_at):
                if blocks_pointer_at(pos):
                    return child
                continue
            if self._window_hit_rect(child).collidepoint(pos):
                return child
        return None

    def _clear_window_titlebar_control_hovers(self) -> None:
        for child in self.children:
            if not self._is_window_like(child):
                continue
            clear_hover = getattr(child, "clear_titlebar_control_hover", None)
            if callable(clear_hover):
                clear_hover()

    def _clear_occluded_window_hovers_for_pointer(
        self, pointer_pos: tuple[int, int] | None
    ) -> bool:
        if not (isinstance(pointer_pos, tuple) and len(pointer_pos) == 2):
            return False
        if self._top_task_panel_at(pointer_pos) is None:
            return False
        self._clear_window_titlebar_control_hovers()
        return True

    def _consume_pointer_for_top_task_panel(
        self, event: GuiEvent, app: GuiApplication, theme: Theme | None = None
    ) -> bool:
        raw = event.pos
        if not (isinstance(raw, tuple) and len(raw) == 2):
            return False
        if event.kind not in {
            EventType.MOUSE_MOTION,
            EventType.MOUSE_BUTTON_DOWN,
            EventType.MOUSE_BUTTON_UP,
            EventType.MOUSE_WHEEL,
        }:
            return False
        top_task_panel = self._top_task_panel_at(raw)
        if top_task_panel is None:
            return False
        self._clear_occluded_window_hovers_for_pointer(raw)
        consumed = bool(top_task_panel.handle_routed_event(event, app, theme=theme))
        if consumed or event.propagation_stopped or event.default_prevented:
            return True
        event.prevent_default()
        event.stop_propagation()
        return True

    def _dispatch_titlebar_control_event(
        self, window: UiNode, event: GuiEvent, app: GuiApplication, theme: Theme | None = None
    ) -> bool:
        handle = getattr(window, "handle_titlebar_control_event", None)
        if not callable(handle):
            return False
        consumed = bool(handle(event, app, theme))
        for request in self._consume_window_titlebar_control_requests(window):
            if self._dispatch_window_titlebar_control_action(window, request, app):
                consumed = True
        if consumed:
            event.prevent_default()
            event.stop_propagation()
        return consumed

    @staticmethod
    def _consume_window_titlebar_control_requests(window: UiNode) -> tuple[str, ...]:
        consume_requests = getattr(window, "consume_titlebar_control_requests", None)
        if callable(consume_requests):
            requests = consume_requests()
            if isinstance(requests, tuple):
                return requests
            if isinstance(requests, list):
                return tuple(requests)
            return ()

        hide_requests: list[str] = []
        consume_hide_click = getattr(window, "consume_hide_control_click_request", None)
        if callable(consume_hide_click) and bool(consume_hide_click()):
            hide_requests.append("hide")
        return tuple(hide_requests)

    def _dispatch_window_titlebar_control_action(
        self, window: UiNode, request: str, app: GuiApplication
    ) -> bool:
        if request == "hide":
            # A presentation may claim the toggle without actually hiding the
            # window (feature hosts are per-feature, so with several windows open the
            # wrong one can accept it). Trust the outcome, not the claim.
            self._set_window_visible_state(window, False, app)
            if bool(getattr(window, "visible", False)):
                window.visible = False
                tile_windows = getattr(app, "tile_windows", None) if app is not None else None
                if callable(tile_windows):
                    try:
                        tile_windows(as_visibility_event=True, force=True)
                    except TypeError:
                        tile_windows()
            return True
        return False

    @staticmethod
    def _window_hit_rect(node: UiNode) -> Rect:
        """On-screen rect: render-zoomed windows are hit-tested where they draw."""
        display = getattr(node, "display_rect", None)
        return display if isinstance(display, Rect) else node.rect

    @staticmethod
    def _window_zoom(window: UiNode) -> float:
        return float(getattr(window, "zoom", 1.0) or 1.0)

    @classmethod
    def _is_window_full_scale(cls, window: UiNode) -> bool:
        """True when the window is drawn at 100% (the focused/main window)."""
        return cls._window_zoom(window) >= 1.0 - 1e-3

    @staticmethod
    def _is_titlebar_press(window: UiNode, pos: tuple[int, int]) -> bool:
        """True when the press is in the window's free titlebar area."""
        checker = getattr(window, "is_in_titlebar", None)
        if not callable(checker):
            return False
        return bool(checker(pos))

    @staticmethod
    def _window_layout_enabled(app: GuiApplication) -> bool:
        checker = getattr(app, "is_window_layout_enabled", None)
        if callable(checker):
            try:
                return bool(checker())
            except Exception:
                return False
        tiling = getattr(app, "window_tiling", None)
        return bool(getattr(tiling, "enabled", False))

    def _is_window_click_target(self, child: UiNode, pos: tuple[int, int]) -> bool:
        return bool(self._is_window_like(child) and self._window_hit_rect(child).collidepoint(pos))

    @staticmethod
    def _set_window_visible_state(
        window: UiNode, next_visible: bool, app: GuiApplication
    ) -> bool:
        for presentation in _PanelControlWindowsMixin._iter_window_presentations(app):
            handle_window_toggle = getattr(presentation, "handle_window_toggle", None)
            if callable(handle_window_toggle) and bool(
                handle_window_toggle(window, bool(next_visible))
            ):
                return True
        setter = _PanelControlWindowsMixin._resolve_window_visibility_setter(app, window)
        if setter is not None:
            setter(bool(next_visible))
            return True
        return False

    @classmethod
    def _window_in_task_bar(cls, window: UiNode, app: GuiApplication) -> bool:
        """True when the window has an entry in the task bar's window list."""
        for presentation in cls._iter_window_presentations(app):
            checker = getattr(presentation, "has_task_bar_entry", None)
            if callable(checker):
                try:
                    if checker(window):
                        return True
                except Exception:
                    pass
                continue
            # Older/stub presentations: fall back to registration membership.
            checker = getattr(presentation, "has_window", None)
            if callable(checker):
                try:
                    if checker(window):
                        return True
                except Exception:
                    pass
                continue
            bindings = getattr(presentation, "bindings", None)
            get_window = getattr(presentation, "get_window", None)
            if callable(bindings) and callable(get_window):
                try:
                    for binding in bindings():
                        key = getattr(binding, "key", None)
                        if key is not None and get_window(key) is window:
                            return True
                except Exception:
                    pass
        return False

    @staticmethod
    def _iter_window_presentations(app: GuiApplication) -> Iterator[object]:
        app_presentation = getattr(app, "window_presentation", None)
        if app_presentation is not None:
            yield app_presentation
        features = getattr(app, "features", None)
        feature_hosts = getattr(features, "_feature_hosts", None)
        if isinstance(feature_hosts, dict):
            for host in feature_hosts.values():
                host_presentation = getattr(host, "window_presentation", None)
                if host_presentation is not None and host_presentation is not app_presentation:
                    yield host_presentation

    @staticmethod
    def _resolve_window_visibility_setter(
        app: GuiApplication, window: UiNode
    ) -> Callable[[bool], None] | None:
        control_id = str(getattr(window, "control_id", "")).strip()
        if not control_id.endswith("_window"):
            return None
        window_key = control_id[: -len("_window")]
        if not window_key:
            return None
        method_name = f"set_{window_key}_window_visible"

        app_method = getattr(app, method_name, None)
        if callable(app_method):
            return app_method

        features = getattr(app, "features", None)
        feature_hosts = getattr(features, "_feature_hosts", None)
        if isinstance(feature_hosts, dict):
            for host in feature_hosts.values():
                host_method = getattr(host, method_name, None)
                if callable(host_method):
                    return host_method
        return None

    def _set_active_window(self, window: UiNode) -> None:
        is_valid_target = (
            window in self.children
            and self._is_window_like(window)
            and window.visible
            and window.enabled
        )
        target = window if is_valid_target else self._next_top_visible_window(excluding=window)
        if target is None:
            self._clear_active_windows()
            return
        for candidate in self.children:
            if self._is_window_like(candidate):
                self._set_window_active_state(candidate, candidate is target)

    def _clear_active_windows(self) -> None:
        active_window = self._active_window
        if (
            active_window is not None
            and active_window in self.children
            and self._is_window_like(active_window)
        ):
            self._set_window_active_state(active_window, False)
            return
        for candidate in self.children:
            if self._is_window_like(candidate) and candidate.active:
                self._set_window_active_state(candidate, False)

    def _next_top_visible_window(self, excluding: UiNode | None = None) -> UiNode | None:
        for child in reversed(self.children):
            if child is excluding:
                continue
            if child.visible and child.enabled and self._is_window_like(child):
                return child
        return None

    def _top_visible_window(self) -> UiNode | None:
        for child in reversed(self.children):
            if child.visible and child.enabled and self._is_window_like(child):
                return child
        return None

    def _on_window_visibility_changed(
        self, window: UiNode, old_visible: bool, new_visible: bool
    ) -> None:
        if old_visible == new_visible:
            return
        if new_visible:
            self._raise_window(window)
            if window.enabled:
                self._set_active_window(window)
            else:
                self._set_window_active_state(window, False)
                next_window = self._next_top_visible_window(excluding=window)
                if next_window is None:
                    self._clear_active_windows()
                else:
                    self._set_active_window(next_window)
            return
        if self._drag_window is window:
            self._pending_capture_release_owner_id = window.control_id
            self._drag_window = None
            self._drag_last_pos = None
            self._drag_offset = None
            self._drag_blocked_last = False
        self._set_window_active_state(window, False)
        next_window = self._next_top_visible_window(excluding=window)
        if next_window is None:
            self._clear_active_windows()
            return
        self._set_active_window(next_window)

    def _on_window_enabled_changed(
        self, window: UiNode, old_enabled: bool, new_enabled: bool
    ) -> None:
        if old_enabled == new_enabled:
            return
        if not window.visible:
            if self._drag_window is window:
                self._pending_capture_release_owner_id = window.control_id
                self._drag_window = None
                self._drag_last_pos = None
                self._drag_offset = None
                self._drag_blocked_last = False
            self._set_window_active_state(window, False)
            return
        if not new_enabled:
            was_active = bool(cast("WindowControl", window).active)
            if self._drag_window is window:
                self._pending_capture_release_owner_id = window.control_id
                self._drag_window = None
                self._drag_last_pos = None
                self._drag_offset = None
                self._drag_blocked_last = False
            self._set_window_active_state(window, False)
            if not was_active:
                return
            next_window = self._next_top_visible_window(excluding=window)
            if next_window is None:
                self._clear_active_windows()
            else:
                self._set_active_window(next_window)
            return
        active_window = self._active_window
        if active_window is not None and (
            active_window not in self.children
            or not (
                active_window.visible
                and active_window.enabled
                and self._is_window_like(active_window)
            )
        ):
            active_window = None
        if active_window is None:
            self._set_active_window(window)

    def _raise_window(self, window: UiNode) -> None:
        if window in self.children:
            self.children.remove(window)
            self.children.append(window)
        if window.visible and window.enabled:
            self._set_active_window(window)
            return
        active_window = self._top_visible_window()
        if active_window is None:
            self._clear_active_windows()
            return
        self._set_active_window(active_window)
