from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, TypeGuard, cast

from pygame import Rect

from ...events.gui_event import GuiEvent, EventType
from ..base._hit_space import draw_ratio
from ..base.ui_node import ControlContainer, UiNode

if TYPE_CHECKING:
    import pygame
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme
    from ...layout.constraint_layout import ConstraintLayout
    from ...graphics.built_in_factory import InteractiveVisuals
    from ..chrome.window_control import WindowControl


def _drawn_rect_for(window: WindowControl) -> Rect:
    """The window as drawn on screen: its ``display_rect`` (one zoom transform, top-left anchored).

    Windows scale from their top-left, not about their centre — ``display_rect`` is the property
    the renderer and the titlebar hit-test both use, so the drag must measure the grab against the
    same rect or the two disagree by the scaling inset.
    """
    display = getattr(window, "display_rect", None)
    if isinstance(display, Rect) and display.width > 0 and display.height > 0:
        return Rect(display)
    rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
    zoom = float(getattr(window, "zoom", 1.0) or 1.0)
    if abs(zoom - 1.0) < 1e-6 or rect.width <= 0 or rect.height <= 0:
        return rect
    return Rect(
        rect.x, rect.y, max(1, round(rect.width * zoom)), max(1, round(rect.height * zoom))
    )


def _grab_fraction(window: WindowControl, point: tuple[int, int]) -> tuple[float, float]:
    """Where the pointer grabbed the drawn window, as a fraction of its size (0..1)."""
    shown = _drawn_rect_for(window)
    if shown.width <= 0 or shown.height <= 0:
        return (0.5, 0.5)
    return (
        (float(point[0]) - float(shown.left)) / float(shown.width),
        (float(point[1]) - float(shown.top)) / float(shown.height),
    )


class PanelControl(UiNode, ControlContainer):
    """Container control that owns child controls."""

    def __init__(self, control_id: str, rect: Rect, draw_background: bool = True, constraints: ConstraintLayout | None = None) -> None:
        super().__init__(control_id, rect)
        self.children: list[UiNode] = []
        self.draw_background = bool(draw_background)
        self.constraints: ConstraintLayout | None = constraints
        self._constraints_dirty = constraints is not None
        self._visuals: InteractiveVisuals | None = None
        self._drag_window: WindowControl | None = None
        self._drag_last_pos: tuple[int, int] | None = None
        self._drag_offset: tuple[int, int] | None = None
        self._drag_moved: bool | None = None
        self._drag_raised = False
        # Button of a navigation press that was consumed with its window, so the
        # matching release is swallowed too (no orphan up reaches a control).
        self._swallowed_click_button: int | None = None
        self._active_window: UiNode | None = None
        self._pending_capture_release_owner_id: str | None = None
        self._visual_size: tuple[int, int] | None = None
        self._drag_pointer_sync_pending = False
        self._drag_blocked_last = False
        self._drag_shear_gutter_px = 5

    def end_window_drag(self, app: GuiApplication | None = None, *, release_pos: tuple[int, int] | None = None) -> bool:
        """End active title-bar dragging and release pointer capture when owned."""
        if self._drag_window is None:
            return False
        dragged_window = self._drag_window
        drag_end_pos = release_pos if release_pos is not None else self._drag_last_pos
        drag_moved = self._drag_moved is not False
        if hasattr(self._drag_window, "on_titlebar_drag_end"):
            self._drag_window.on_titlebar_drag_end(drag_end_pos, blocked=self._drag_blocked_last)
        if (
            app is not None
            and hasattr(app, "pointer_capture")
            and app.pointer_capture.is_owned_by(self._drag_window.control_id)
        ):
            app.pointer_capture.end(self._drag_window.control_id)
        # Drop the grab record: the layout re-anchors a window whenever these are set, so leaving
        # them behind made every later zoom change yank the window toward a stale pointer and its
        # animations jumped around.
        dragged_window = self._drag_window
        self._drag_window = None
        if dragged_window is not None:
            dragged_window._drag_grab_fraction = None
            dragged_window._drag_grab_pointer = None
        self._drag_last_pos = None
        self._drag_offset = None
        tiling = getattr(app, "window_tiling", None) if app is not None else None
        reset_preview = getattr(tiling, "reset_drag_preview", None)
        if callable(reset_preview):
            # The drag session and the preview diagnostics must not outlive the gesture -- a
            # stale session is exactly what makes the next drag stop following the pointer. The
            # latched preview may: the drop runs right after this reset and commits exactly the
            # plan the preview was showing; the commit consumes the latch and the next
            # gesture's press clears any leftover.
            reset_preview()
        self._drag_pointer_sync_pending = False
        self._drag_blocked_last = False
        self._drag_moved = None
        self._drag_raised = False

        # Re-apply window layout from post-drag positions.
        if app is not None:
            self._reset_window_tiling_drag_preview(app)
            if not drag_moved:
                # A titlebar click without movement is not a reorder gesture;
                # leave the committed layout/z-order exactly as it was.
                return True
            tile_windows = getattr(app, "tile_windows", None)
            is_window_layout_enabled = getattr(app, "is_window_layout_enabled", None)
            if not callable(is_window_layout_enabled):
                is_window_layout_enabled = getattr(app, "is_window_tiling_enabled", None)
            auto_layout_enabled = True
            if callable(is_window_layout_enabled):
                auto_layout_enabled = bool(is_window_layout_enabled())
            if auto_layout_enabled:
                window_tiling = getattr(app, "window_tiling", None)
                arrange_drop = getattr(window_tiling, "arrange_windows_for_drop", None)
                if callable(arrange_drop):
                    try:
                        arrange_drop(dragged_window, drag_end_pos, promoted_windows=(dragged_window,))
                    except TypeError:
                        arrange_drop(dragged_window, drag_end_pos)
                elif callable(tile_windows):
                    tile_windows()
        return True

    def _window_drag_limits(self, window: UiNode, app: GuiApplication) -> tuple[int, int, int, int] | None:
        bounded_area_rect = getattr(app, "bounded_area_rect", None)
        if not callable(bounded_area_rect):
            return None

        allowed_rect = Rect(bounded_area_rect())
        # A render-zoomed window occupies its DISPLAY rect on screen; clamping by
        # the natural rect stopped it halfway down the work area.
        display = getattr(window, "display_rect", None)
        if display is not None:
            width, height = int(display.width), int(display.height)
        else:
            width, height = int(window.rect.width), int(window.rect.height)

        min_left = int(allowed_rect.left)
        max_left = int(allowed_rect.right - width)

        top_limit = int(allowed_rect.top)
        max_top = int(allowed_rect.bottom - height)
        return (min_left, max_left, top_limit, max_top)

    @staticmethod
    def _note_blocked_drag_directions(
        window: WindowControl, attempted_dx: int, attempted_dy: int, applied_dx: int, applied_dy: int
    ) -> None:
        """Record which way the drag clamp stopped the window.

        The clamp keeps the pointer and the window inside the bounds together, so the pointer can
        never reach the right or bottom screen edge while dragging a large window. The *blocking*
        is the signal: if the drag wanted to move down/right and the clamp refused, the user is
        pushing the window against that edge. The tiler reads this on release.
        """
        # Replace, never accumulate: the record describes *this* motion. Accumulating made a drag
        # that touched both ends report {'top', 'bottom'} for the rest of the gesture, which pinned
        # the preview to an edge row and stopped it following the pointer (see the drag trace).
        blocked: set[str] = set()
        window._drag_blocked_edges = blocked
        if attempted_dy > 0 and applied_dy < attempted_dy:
            blocked.add("bottom")
        elif attempted_dy < 0 and applied_dy > attempted_dy:
            blocked.add("top")
        if attempted_dx > 0 and applied_dx < attempted_dx:
            blocked.add("right")
        elif attempted_dx < 0 and applied_dx > attempted_dx:
            blocked.add("left")

    def _clamp_window_drag_target(self, window: UiNode, target_x: int, target_y: int, app: GuiApplication) -> tuple[int, int]:
        limits = self._window_drag_limits(window, app)
        if limits is None:
            return (int(target_x), int(target_y))

        min_left, max_left, top_limit, max_top = limits
        proposed_rect = Rect(window.rect)
        proposed_rect.topleft = (int(target_x), int(target_y))

        if max_left < min_left:
            proposed_rect.left = min_left
        else:
            proposed_rect.left = max(min_left, min(int(proposed_rect.left), max_left))

        if max_top < top_limit or proposed_rect.top < top_limit:
            proposed_rect.top = top_limit
        elif proposed_rect.top > max_top:
            proposed_rect.top = max_top

        return (int(proposed_rect.left), int(proposed_rect.top))

    def _should_suppress_drag_shear(
        self,
        window: UiNode,
        app: GuiApplication,
        *,
        attempted_dx: int,
        attempted_dy: int,
        drag_blocked: bool,
    ) -> bool:
        limits = self._window_drag_limits(window, app)
        if limits is None:
            return bool(drag_blocked)

        min_left, max_left, top_limit, max_top = limits
        gutter = max(1, int(self._drag_shear_gutter_px))

        left = int(window.rect.left)
        top = int(window.rect.top)
        at_left = left <= (int(min_left) + gutter)
        at_right = left >= (int(max_left) - gutter)
        at_top = top <= (int(top_limit) + gutter)
        at_bottom = top >= (int(max_top) - gutter)

        # Left/right gutters intentionally hard-disable shear to avoid visual
        # jitter at horizontal clamp boundaries.
        if at_left or at_right:
            return True

        push_x = (at_left and attempted_dx < 0) or (at_right and attempted_dx > 0)
        push_y = (at_top and attempted_dy < 0) or (at_bottom and attempted_dy > 0)

        if push_x:
            # Preserve shear while moving along an edge; only suppress when
            # pressure into the edge dominates tangential motion.
            push_mag_x = abs(int(attempted_dx))
            tangent_mag_x = abs(int(attempted_dy))
            if push_mag_x >= tangent_mag_x:
                return True

        if push_y:
            push_mag_y = abs(int(attempted_dy))
            tangent_mag_y = abs(int(attempted_dx))
            if push_mag_y >= tangent_mag_y:
                return True

        return False

    def _set_drag_logical_pointer(self, app: GuiApplication, pointer_pos: tuple[int, int]) -> None:
        if not (hasattr(app, "set_logical_pointer_position") and callable(app.set_logical_pointer_position)):
            return
        app.set_logical_pointer_position((int(pointer_pos[0]), int(pointer_pos[1])), apply_constraints=False)
        self._drag_pointer_sync_pending = True

    def _cancel_window_tiling_motion(self, window: UiNode, app: GuiApplication) -> None:
        """Stop per-window tiling animation so drag stays mouse-anchored."""
        tweens = getattr(app, "tweens", None)
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            try:
                cancel_for_tag(f"window_tiling:{id(window)}")
            except Exception:
                pass
        win = cast("WindowControl", window)
        win._window_tiling_animating = False
        win._window_zoom_animating = False
        win._window_zoom_animation_reference = None
        win._window_zoom_animation_target = None
        win._window_zoom_warm_at = None
        win._window_tiling_animation_deadline = None
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        win._window_tiling_target_rect = Rect(int(rect.x), int(rect.y), int(rect.width), int(rect.height))

    def _preview_window_tiling_during_drag(self, window: UiNode, pointer_pos: tuple[int, int] | None, app: GuiApplication) -> None:
        """Live-reflow the non-dragged windows toward the drop slot under the pointer."""
        if app is None or window is None or not (isinstance(pointer_pos, tuple) and len(pointer_pos) == 2):
            return
        is_window_layout_enabled = getattr(app, "is_window_layout_enabled", None)
        if not callable(is_window_layout_enabled):
            is_window_layout_enabled = getattr(app, "is_window_tiling_enabled", None)
        if callable(is_window_layout_enabled) and not bool(is_window_layout_enabled()):
            return
        window_tiling = getattr(app, "window_tiling", None)
        arrange_during_drag = getattr(window_tiling, "arrange_windows_during_drag", None)
        if not callable(arrange_during_drag):
            return
        try:
            arrange_during_drag(window, (int(pointer_pos[0]), int(pointer_pos[1])))
        except Exception:
            pass

    def _reset_window_tiling_drag_preview(self, app: GuiApplication) -> None:
        """Clear any latched drag-preview slot so a fresh drag starts clean."""
        if app is None:
            return
        window_tiling = getattr(app, "window_tiling", None)
        reset_preview = getattr(window_tiling, "reset_drag_preview", None)
        if callable(reset_preview):
            try:
                reset_preview()
            except Exception:
                pass

    def _mark_constraints_dirty(self) -> None:
        self._constraints_dirty = self.constraints is not None

    def _apply_constraints_if_dirty(self) -> None:
        if not self._constraints_dirty or self.constraints is None:
            return
        self.constraints.apply(self.rect)
        self._constraints_dirty = False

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

    def _clear_occluded_window_hovers_for_pointer(self, pointer_pos: tuple[int, int] | None) -> bool:
        if not (isinstance(pointer_pos, tuple) and len(pointer_pos) == 2):
            return False
        if self._top_task_panel_at(pointer_pos) is None:
            return False
        self._clear_window_titlebar_control_hovers()
        return True

    def _consume_pointer_for_top_task_panel(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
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

    def _dispatch_titlebar_control_event(self, window: UiNode, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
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

    def _dispatch_window_titlebar_control_action(self, window: UiNode, request: str, app: GuiApplication) -> bool:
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
        for presentation in PanelControl._iter_window_presentations(app):
            handle_window_toggle = getattr(presentation, "handle_window_toggle", None)
            if callable(handle_window_toggle) and bool(handle_window_toggle(window, bool(next_visible))):
                return True
        setter = PanelControl._resolve_window_visibility_setter(app, window)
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
    def _resolve_window_visibility_setter(app: GuiApplication, window: UiNode) -> Callable[[bool], None] | None:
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
            window in self.children and self._is_window_like(window) and window.visible and window.enabled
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
        if active_window is not None and active_window in self.children and self._is_window_like(active_window):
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

    def _on_window_visibility_changed(self, window: UiNode, old_visible: bool, new_visible: bool) -> None:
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

    def _on_window_enabled_changed(self, window: UiNode, old_enabled: bool, new_enabled: bool) -> None:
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

    def add(self, child: UiNode) -> UiNode:
        """Attach one child control and return it."""
        return self.add_child(child)

    def add_child(self, child: UiNode) -> UiNode:
        added = super().add_child(child)
        self._mark_constraints_dirty()
        self._apply_constraints_if_dirty()
        return added

    def add_at(self, child: UiNode, rel_x: int = 0, rel_y: int = 0) -> UiNode:
        """Attach *child* at a position relative to this panel's top-left corner.

        The child's rect dimensions are preserved; only its position is adjusted
        so that ``(0, 0)`` maps to this panel's ``rect.topleft``.  This is the
        preferred way to add children whose layout is expressed in panel-local
        coordinates rather than screen-space coordinates.

        Example::

            overlay.add_at(label, rel_x=8, rel_y=6)
        """
        offset_x = int(rel_x)
        offset_y = int(rel_y)
        # Track panel-local offsets so these children stay anchored if the panel moves.
        child._panel_local_offset = offset_x, offset_y
        child.rect.left = self.rect.left + offset_x
        child.rect.top = self.rect.top + offset_y
        return self.add(child)

    def set_rect(self, rect: Rect) -> None:
        old_rect = Rect(self.rect)
        super().set_rect(rect)
        if self.rect.topleft == old_rect.topleft:
            if self.rect.size != old_rect.size:
                self._mark_constraints_dirty()
                self._apply_constraints_if_dirty()
            return
        for child in self.children:
            local_offset = getattr(child, "_panel_local_offset", None)
            if (
                isinstance(local_offset, tuple)
                and len(local_offset) == 2
                and isinstance(local_offset[0], int)
                and isinstance(local_offset[1], int)
            ):
                child.set_pos(self.rect.left + local_offset[0], self.rect.top + local_offset[1])
        self._mark_constraints_dirty()
        self._apply_constraints_if_dirty()

    def set_pos(self, x: int, y: int) -> None:
        old_topleft = self.rect.topleft
        super().set_pos(x, y)
        if self.rect.topleft != old_topleft:
            for child in self.children:
                local_offset = getattr(child, "_panel_local_offset", None)
                if (
                    isinstance(local_offset, tuple)
                    and len(local_offset) == 2
                    and isinstance(local_offset[0], int)
                    and isinstance(local_offset[1], int)
                ):
                    child.set_pos(self.rect.left + local_offset[0], self.rect.top + local_offset[1])
            self._mark_constraints_dirty()
            self._apply_constraints_if_dirty()

    def resize(self, width: int, height: int) -> None:
        old_size = self.rect.size
        super().resize(width, height)
        if self.rect.size != old_size:
            self._mark_constraints_dirty()
            self._apply_constraints_if_dirty()

    @property
    def child_count(self) -> int:
        """Return the number of direct children."""
        return len(self.children)

    def has_child(self, child: UiNode) -> bool:
        """Return True when *child* is a direct child of this panel."""
        return child in self.children

    def window_count(self) -> int:
        """Return the number of direct children that are window-type nodes."""
        return sum(1 for c in self.children if self._is_window_like(c))

    def clear_children(self, *, dispose: bool = False) -> int:
        """Remove all direct children and return the count removed.

        Calls ``remove()`` for each child so that window management hooks
        (activation, drag-cancel) run correctly. Pass ``dispose=True`` to
        also call ``dispose()`` on every removed child.
        """
        count = 0
        for child in list(self.children):
            if self.remove(child, dispose=dispose):
                count += 1
        return count

    def remove(self, child: UiNode, *, dispose: bool = False) -> bool:
        if child not in self.children:
            return False

        was_window = self._is_window_like(child)
        was_active_window = bool(was_window and cast("WindowControl", child).active)

        if self._drag_window is child:
            self._pending_capture_release_owner_id = child.control_id
            self._drag_window = None
            self._drag_last_pos = None
            self._drag_offset = None

        if was_window:
            self._set_window_active_state(child, False)

        if not self.remove_child(child, dispose=dispose):
            return False

        if was_active_window:
            next_window = self._top_visible_window()
            if next_window is None:
                self._clear_active_windows()
            else:
                self._set_active_window(next_window)
        self._mark_constraints_dirty()
        self._apply_constraints_if_dirty()
        return True

    def set_constraints(self, constraints: ConstraintLayout | None) -> None:
        self.constraints = constraints
        self._mark_constraints_dirty()
        self._apply_constraints_if_dirty()

    def _reapply_constraints(self) -> None:
        self._apply_constraints_if_dirty()

    def update(self, dt_seconds: float) -> None:
        self._reapply_constraints()
        for child in self.children:
            if child.visible or bool(getattr(child, "is_visibility_transition_active", lambda: False)()):
                child.update(dt_seconds)

    def on_event_capture(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        # Release pointer capture if needed
        if self._pending_capture_release_owner_id is not None:
            owner_id = self._pending_capture_release_owner_id
            if app.pointer_capture.is_owned_by(owner_id):
                app.pointer_capture.end(owner_id)
            self._pending_capture_release_owner_id = None

        # Cancel drag if window is no longer valid
        if self._drag_window is not None:
            invalid_drag_window = (
                self._drag_window not in self.children
                or not self._drag_window.visible
                or not self._drag_window.enabled
            )
            if invalid_drag_window:
                if app.pointer_capture.is_owned_by(self._drag_window.control_id):
                    app.pointer_capture.end(self._drag_window.control_id)
                self._drag_window = None
                self._drag_last_pos = None
                self._drag_offset = None

        if (
            self._swallowed_click_button is not None
            and event.is_mouse_up(self._swallowed_click_button)
        ):
            # Consume the release of a navigation press: the press never reached
            # the window, so its controls must not see an orphan release either.
            self._swallowed_click_button = None
            event.prevent_default()
            event.stop_propagation()
            return True

        raw = event.pos

        drag_pointer_event = bool(
            self._drag_window is not None
            and (event.is_mouse_motion() or event.is_mouse_up(1))
        )
        if not drag_pointer_event and self._consume_pointer_for_top_task_panel(event, app, theme=theme):
            return True

        # A fresh pointer press of any button starts a new gesture: drop any
        # stale release latch from a press whose release never arrived.
        if event.is_mouse_down():
            self._swallowed_click_button = None

        if self._drag_window is None and (event.is_mouse_motion() or event.is_mouse_down(1) or event.is_mouse_up(1)):
            pressed_window = None
            for candidate in reversed(self.children):
                if not self._is_window_like(candidate):
                    continue
                is_pressed = getattr(candidate, "is_titlebar_control_pressed", None)
                if callable(is_pressed) and bool(is_pressed()):
                    pressed_window = candidate
                    break
            if (
                pressed_window is not None
                and self._dispatch_titlebar_control_event(pressed_window, event, app, theme)
            ):
                return True

            if isinstance(raw, tuple) and len(raw) == 2:
                top_window = self._top_window_at(raw)
                if (
                    top_window is not None
                    and top_window is not pressed_window
                    and self._dispatch_titlebar_control_event(top_window, event, app, theme)
                ):
                    return True

                if event.is_mouse_motion():
                    for candidate in self.children:
                        if candidate is top_window:
                            continue
                        if not self._is_window_like(candidate):
                            continue
                        is_pressed = getattr(candidate, "is_titlebar_control_pressed", None)
                        if callable(is_pressed) and bool(is_pressed()):
                            continue
                        clear_hover = getattr(candidate, "clear_titlebar_control_hover", None)
                        if callable(clear_hover):
                            clear_hover()

        # A press on a shrunken window is normally a navigation press: the
        # window focuses without growing. If a content control consumes the
        # press, let it operate normally instead — the window stays scaled.
        if (
            self._drag_window is None
            and event.is_mouse_down(1)
            and isinstance(raw, tuple)
            and len(raw) == 2
            and self._window_layout_enabled(app)
        ):
            clicked_window = self._top_window_at(raw)
            if (
                clicked_window is not None
                and not self._is_window_full_scale(clicked_window)
            ) and not self._is_titlebar_press(clicked_window, raw):
                dispatch_content = getattr(
                    clicked_window, "dispatch_content_mouse_event", None
                )
                if callable(dispatch_content) and dispatch_content(
                    event, app, theme
                ):
                    # A control consumed the press: it operates immediately, and
                    # its release arrives through the normal dispatch path like
                    # any full-scale window click — no hold, no delay.
                    self._set_active_window(clicked_window)
                    event.prevent_default()
                    event.stop_propagation()
                    return True
                # No control consumed the press: the window consumes it and
                # gains focus, but does not grow on a single click.
                self._set_active_window(clicked_window)
                self._swallowed_click_button = 1
                event.prevent_default()
                event.stop_propagation()
                return True
                # A titlebar press falls through to the chrome drag path below so
                # a scaled window can still be dragged for reordering.

        # --- Handle window chrome events before children ---
        # Mouse motion: dragging window
        if event.is_mouse_motion() and self._drag_window is not None:
            drag_pointer = raw if isinstance(raw, tuple) and len(raw) == 2 else self._drag_last_pos
            if isinstance(raw, tuple) and len(raw) == 2 and self._drag_window is not None:
                self._drag_window._drag_grab_pointer = (int(raw[0]), int(raw[1]))
            drag_blocked = False
            attempted_dx = 0
            attempted_dy = 0
            if isinstance(raw, tuple) and len(raw) == 2:
                # The grab offset tracks the live zoom: the grabbed titlebar point is a
                # fraction of the drawn box, so a rescale slides it unless the offset
                # follows. The layout's anchored rescale re-anchors the window with the
                # same fraction model, so computing the offset here -- instead of holding
                # the press-time constant or re-measuring it against the previous pointer
                # -- keeps the two writers in agreement: the title stays under the hand
                # through a zoom change, clamped or not, and there is no per-rescale
                # measurement to drift.
                fraction = getattr(self._drag_window, "_drag_grab_fraction", None)
                shown = getattr(self._drag_window, "display_rect", None)
                if (
                    isinstance(fraction, tuple)
                    and len(fraction) == 2
                    and isinstance(shown, Rect)
                    and shown.width > 0
                    and shown.height > 0
                ):
                    self._drag_offset = (
                        round(float(fraction[0]) * int(shown.width)),
                        round(float(fraction[1]) * int(shown.height)),
                    )
                elif self._drag_offset is None:
                    self._drag_offset = (
                        int(raw[0] - self._drag_window.rect.left),
                        int(raw[1] - self._drag_window.rect.top),
                    )
                current_left = int(self._drag_window.rect.left)
                current_top = int(self._drag_window.rect.top)
                target_x = int(raw[0] - self._drag_offset[0])
                target_y = int(raw[1] - self._drag_offset[1])
                attempted_dx = int(target_x - current_left)
                attempted_dy = int(target_y - current_top)
                clamped_x, clamped_y = self._clamp_window_drag_target(self._drag_window, target_x, target_y, app)
                drag_blocked = (clamped_x != target_x) or (clamped_y != target_y)
                dx = int(clamped_x - current_left)
                dy = int(clamped_y - current_top)
                self._drag_window.move_by(dx, dy)
                self._note_blocked_drag_directions(
                    self._drag_window, attempted_dx, attempted_dy, dx, dy
                )
                if self._drag_offset is not None:
                    drag_pointer = (
                        int(self._drag_window.rect.left + self._drag_offset[0]),
                        int(self._drag_window.rect.top + self._drag_offset[1]),
                    )
            else:
                rel = event.rel
                if isinstance(rel, tuple) and len(rel) == 2:
                    dx, dy = int(rel[0]), int(rel[1])
                elif self._drag_last_pos is not None and isinstance(raw, tuple):
                    # raw is not a verified 2-tuple on this path (outer else); guard
                    # against None before indexing — an unresolvable pointer falls
                    # through to the return-False sibling below.
                    dx = int(raw[0] - self._drag_last_pos[0])
                    dy = int(raw[1] - self._drag_last_pos[1])
                else:
                    return False
                attempted_dx = int(dx)
                attempted_dy = int(dy)
                target_x = int(self._drag_window.rect.left + dx)
                target_y = int(self._drag_window.rect.top + dy)
                clamped_x, clamped_y = self._clamp_window_drag_target(self._drag_window, target_x, target_y, app)
                drag_blocked = (clamped_x != target_x) or (clamped_y != target_y)
                applied_dx = int(clamped_x - self._drag_window.rect.left)
                applied_dy = int(clamped_y - self._drag_window.rect.top)
                self._drag_window.move_by(applied_dx, applied_dy)
                self._note_blocked_drag_directions(
                    self._drag_window, attempted_dx, attempted_dy, applied_dx, applied_dy
                )
                if self._drag_offset is not None:
                    drag_pointer = (
                        int(self._drag_window.rect.left + self._drag_offset[0]),
                        int(self._drag_window.rect.top + self._drag_offset[1]),
                    )
                elif self._drag_last_pos is not None:
                    drag_pointer = (
                        int(self._drag_last_pos[0] + applied_dx),
                        int(self._drag_last_pos[1] + applied_dy),
                    )
            if (
                isinstance(raw, tuple)
                and len(raw) == 2
                and isinstance(drag_pointer, tuple)
                and len(drag_pointer) == 2
                and (int(drag_pointer[0]), int(drag_pointer[1])) != (int(raw[0]), int(raw[1]))
            ):
                self._set_drag_logical_pointer(app, (int(drag_pointer[0]), int(drag_pointer[1])))

            if not self._drag_moved and (abs(int(attempted_dx)) + abs(int(attempted_dy))) >= 3:
                # The press became a real drag: only now activate and raise the
                # window so a plain titlebar click has no reorder side effects.
                self._drag_moved = True
                if not self._drag_raised:
                    self._set_active_window(self._drag_window)
                    raise_window = getattr(app, "raise_window", None)
                    if callable(raise_window):
                        raise_window(self._drag_window, relayout=False)
                    else:
                        self._raise_window(self._drag_window)
                    self._drag_raised = True

            shear_suppressed = self._should_suppress_drag_shear(
                self._drag_window,
                app,
                attempted_dx=attempted_dx,
                attempted_dy=attempted_dy,
                drag_blocked=drag_blocked,
            )

            self._drag_last_pos = drag_pointer
            if self._drag_window is not None and isinstance(drag_pointer, tuple):
                # Both motion branches converge here; the preview's anchored rescale reads this,
                # and leaving it at the press position made the window lag behind the pointer
                # (measured: up to 44 px off during a rescale).
                self._drag_window._drag_grab_pointer = (
                    int(drag_pointer[0]),
                    int(drag_pointer[1]),
                )
            self._drag_blocked_last = shear_suppressed
            if hasattr(self._drag_window, "on_titlebar_drag_update"):
                self._drag_window.on_titlebar_drag_update(drag_pointer, blocked=shear_suppressed)
            # The drop aims by the mouse position (intent LAY-033): the pointer owns
            # the aimed row, the within-row order and the gap seam (the edge gesture reads the
            # window's border contact). The reconstructed drag_pointer (clamped
            # window position + grab offset) anchors the rescale and tracks the gesture, but a
            # clamped window must not stand in for the pointer as the aim: aiming by it dropped
            # windows into the row nearest the clamp instead of the row nearest the pointer (the
            # bottom-edge overflow report). In relative-motion capture the logical pointer is a
            # virtual cursor the panel re-anchors to the clamped titlebar on every motion tick
            # (the drag pointer sync), so it never travels past the titlebar; the aim must read
            # the hardware pointer position (raw_pos) to reach the low target zones. raw_pos
            # first, then the logical pointer, then the reconstructed drag point.
            aim_pointer = (
                event.raw_pos
                if isinstance(event.raw_pos, tuple) and len(event.raw_pos) == 2
                else raw
                if isinstance(raw, tuple) and len(raw) == 2
                else drag_pointer
            )
            self._preview_window_tiling_during_drag(self._drag_window, aim_pointer, app)
            event.prevent_default()
            event.stop_propagation()
            return True

        # Mouse up: end drag
        if event.is_mouse_up(1) and self._drag_window is not None:
            pointer_capture_owned = app.pointer_capture.is_owned_by(self._drag_window.control_id)
            was_relative_capture = bool(pointer_capture_owned and app.pointer_capture.use_relative_motion)
            # Capture the pending-sync flag BEFORE end_window_drag clears it,
            # otherwise the sync decision below can never observe it.
            pending_pointer_sync = self._drag_pointer_sync_pending
            self.end_window_drag(app, release_pos=raw)
            if was_relative_capture:
                logical_pointer = getattr(app, "logical_pointer_pos", None)
                raw_pointer = event.raw_pos if isinstance(event.raw_pos, tuple) and len(event.raw_pos) == 2 else raw
                if (
                    pending_pointer_sync
                    or not (isinstance(logical_pointer, tuple) and len(logical_pointer) == 2)
                    or not (isinstance(raw_pointer, tuple) and len(raw_pointer) == 2)
                    or (int(logical_pointer[0]), int(logical_pointer[1])) != (int(raw_pointer[0]), int(raw_pointer[1]))
                ) and (
                    hasattr(app, "sync_pointer_to_logical_position")
                    and callable(app.sync_pointer_to_logical_position)
                ):
                    app.sync_pointer_to_logical_position(logical_pointer)
            event.prevent_default()
            event.stop_propagation()
            return True

        # Mouse down: check window chrome (titlebar/lower control)
        if event.is_mouse_down(1) and isinstance(raw, tuple) and len(raw) == 2:
            # Check all windows, topmost first
            for window in reversed(self.children):
                if not self._is_window_like(window) or not window.visible or not window.enabled:
                    continue
                if self._window_hit_rect(window).collidepoint(raw):
                    if self._is_titlebar_press(window, raw):
                        # Start a potential drag without raising or reordering.
                        # Focus/activate immediately (a titlebar click is a focus
                        # gesture); only raise/reorder once movement starts.
                        self._set_active_window(window)
                        self._drag_window = window
                        window._drag_blocked_edges = set()
                        _tiling = getattr(app, "window_tiling", None)
                        if _tiling is not None:
                            # A new gesture starts with no latched preview or session from the
                            # previous one. The latch survives the drag-end reset because the drop
                            # consumes it right after; this clears the leftovers of a gesture that
                            # ended without a drop (a click without movement, or a window
                            # invalidated mid-gesture).
                            _tiling._drag_preview_rows = None
                            _tiling._drag_preview_plan = None
                            _tiling._drag_session_rects = None
                            _tiling._drag_session_zooms = None
                        self._drag_last_pos = raw
                        # Remember the grab on the window itself: the layout keeps the window
                        # under the pointer when a drop preview rescales it, and it must not need
                        # a reference to this panel to do that.
                        window._drag_grab_fraction = _grab_fraction(window, raw)
                        window._drag_grab_pointer = (int(raw[0]), int(raw[1]))
                        self._drag_offset = (
                            int(raw[0] - window.rect.left),
                            int(raw[1] - window.rect.top),
                        )
                        self._drag_blocked_last = False
                        self._drag_moved = False
                        self._drag_raised = False
                        self._cancel_window_tiling_motion(window, app)
                        self._reset_window_tiling_drag_preview(app)
                        if getattr(window, "window_effects", {}).get("shear_enabled", True):
                            focus_manager = getattr(app, "focus", None)
                            if focus_manager is not None and hasattr(focus_manager, "clear_focus"):
                                focus_manager.clear_focus()
                        if hasattr(window, "on_titlebar_drag_start"):
                            window.on_titlebar_drag_start(raw, app.surface)
                        app.pointer_capture.begin(window.control_id, app.surface.get_rect(), use_relative_motion=True)
                        self._drag_pointer_sync_pending = False
                        event.prevent_default()
                        event.stop_propagation()
                        return True
                    # Body press: a single press activates the window and
                    # passes through to the contents.
                    self._set_active_window(window)
                    raise_window = getattr(app, "raise_window", None)

                    if callable(raise_window):
                        raise_window(window, relayout=False)
                    else:
                        self._raise_window(window)
                    return self._dispatch_children(event, app, reverse=False, theme=theme)
                    break

        # --- End window chrome handling ---

        # End drag if command palette is open or window cycle event
        if (
            hasattr(app, "overlay")
            and callable(getattr(app.overlay, "has_overlay", None))
            and app.overlay.has_overlay("__command_palette__")
        ):
            self.end_window_drag(app)

        # Fallback: dispatch to children
        return self._dispatch_children(event, app, reverse=False, theme=theme)

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if self._consume_pointer_for_top_task_panel(event, app, theme=theme):
            return True
        return self._dispatch_children(event, app, reverse=True, theme=theme)

    def on_event_bubble(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if self._consume_pointer_for_top_task_panel(event, app, theme=theme):
            return True
        return self._dispatch_children(event, app, reverse=True, theme=theme)

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        self.draw_screen_phase(surface, theme)
        self.draw_window_phase(surface, theme)

    def draw_screen_phase(self, surface: pygame.Surface, theme: ColorTheme, app: GuiApplication | None = None) -> None:
        """Draw panel background and non-window children (screen lifecycle layer).

        The focused control is drawn last so that any content it draws outside its
        assigned rect stays on top of other controls.
        """
        if self.draw_background:
            factory = theme.graphics_factory
            visual_size = (self.rect.width, self.rect.height)
            if self._visuals is None or self._visual_size != visual_size:
                self._visuals = factory.build_frame_visuals(self.rect)
                self._visual_size = visual_size
            selected = factory.resolve_visual_state(
                self._visuals,
                visible=self.visible,
                enabled=self.enabled,
                armed=False,
                hovered=False,
            )
            surface.blit(selected, self.rect)

        # Identify the focused child (if any) to draw it last
        focused_child = None
        if app is not None and hasattr(app, 'focus') and app.focus is not None:
            focused_node = app.focus.focused_node
            if focused_node is not None and focused_node in self.children and not self._is_window_like(focused_node):
                focused_child = focused_node

        # Draw non-focused, non-window children
        for child in self.children:
            if self._is_window_like(child):
                continue
            if child is focused_child:
                # Skip focused child for now; draw it last
                continue
            if child.visible:
                child.draw(surface, theme)

        # Draw the focused child last so its extra rendering stays on top
        if focused_child is not None and focused_child.visible:
            focused_child.draw(surface, theme)

    def _draw_drop_indicator(
        self,
        surface: pygame.Surface,
        rect: Rect,
        theme: ColorTheme | None,
        inset_edge: str | None = None,
        inset_px: int = 0,
    ) -> None:
        """Paint the drop-target hint: a translucent fill plus a solid outline.

        Both target kinds share one look -- the window's landing box (``kind ==
        "slot"``, a join/reorder inside an existing row) and the row pad (``kind
        == "row"``, a row the gesture opens between rows) -- so the target reads
        as the same "here" language regardless of which kind it is: a solid
        ``theme.highlight`` outline (1 px, the former dashed hint's line weight)
        around a translucent highlight fill. Tolerates a missing theme (no colour
        to draw with).

        When the landing box is inset from the work-area side the gesture pushed
        toward (``inset_edge`` set, ``inset_px`` > 0 -- a lateral splice whose centred
        row strip falls short of the side), the cue sharpens: the outline thickens to
        2 px and a connector is painted across the gap to the work-area edge, so the
        shortfall reads as the intended landing instead of a missed target.
        """
        if theme is None:
            return
        color = getattr(theme, "highlight", None)
        if color is None or rect.width <= 0 or rect.height <= 0:
            return
        import pygame

        rgb = tuple(color[:3])
        inset = inset_edge in ("left", "right") and inset_px > 0
        previous_clip = surface.get_clip()
        clip_rect = previous_clip.clip(rect)
        if clip_rect.width <= 0 or clip_rect.height <= 0:
            return
        surface.set_clip(clip_rect)
        # Chrome hairlines are design pixels (PD-20): resolve the outline weight
        # through the draw ratio so the hint frame matches the resolved chrome
        # around it at display scale != 1. Identity keeps the raw 1px/2px.
        ratio = draw_ratio(theme)
        outline = max(1, round((2 if inset else 1) * ratio))
        try:
            # Translucent fill: a per-pixel-alpha surface blitted onto the target (the
            # desktop surface may not be SRCALPHA, so a plain fill would be opaque).
            fill = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
            fill.fill((*rgb, 70))
            surface.blit(fill, rect.topleft)
            # Solid outline in the highlight colour, drawn inside the rect's edges.
            # Thickened when the landing is inset from the pushed side so the
            # emphasized box reads as "here, short of the edge you pushed toward".
            pygame.draw.rect(surface, rgb, rect, width=outline)
        finally:
            surface.set_clip(previous_clip)
        if inset and inset_edge is not None:
            self._draw_inset_gap_connector(surface, rect, rgb, inset_edge, inset_px, ratio)

    def _draw_inset_gap_connector(
        self,
        surface: pygame.Surface,
        rect: Rect,
        rgb: tuple[int, ...],
        inset_edge: str,
        inset_px: int,
        ratio: float = 1.0,
    ) -> None:
        """Paint the connector across the gap between an inset landing and the pushed side.

        A horizontal line runs from the landing box's edge toward the work-area side
        the gesture pushed toward, with a short vertical tick marking that edge. The
        connector makes the shortfall legible: the landing is here, the side is there,
        and the gap between them is the inset. Drawn under the panel's own clip, so it
        never spills outside the panel.

        ``ratio`` is the draw ratio of the active theme (PD-20): the line weight and
        tick bounds are design chrome and resolve with it; identity keeps the raw
        2px/8-24px values.
        """
        import pygame

        cy = rect.centery
        tick_lo = max(1, round(8 * ratio))
        tick_hi = max(1, round(24 * ratio))
        tick = max(tick_lo, min(tick_hi, rect.height))
        weight = max(1, round(2 * ratio))
        if inset_edge == "right":
            start_x = rect.right
            end_x = rect.right + inset_px
        else:
            start_x = rect.left
            end_x = rect.left - inset_px
        pygame.draw.line(surface, rgb, (start_x, cy), (end_x, cy), width=weight)
        pygame.draw.line(
            surface, rgb, (end_x, cy - tick // 2), (end_x, cy + tick // 2), width=weight
        )

    def draw_window_phase(self, surface: pygame.Surface, theme: ColorTheme, app: GuiApplication | None = None) -> None:
        """Draw window children (window lifecycle layer), optionally with per-window hints.

        Window draw order follows child z-order strictly so visual layering
        matches input hit-testing and window-management ordering.
        """
        def _is_actively_shear_dragging(window: UiNode) -> bool:
            if not self._is_window_like(window):
                return False
            controller = getattr(window, "shear_controller", None)
            return bool(getattr(controller, "dragging", False))

        def _is_transition_renderable(window: UiNode) -> bool:
            return bool(getattr(window, "is_visibility_transition_renderable", lambda: False)())

        def _should_draw_window(window: UiNode) -> bool:
            return bool(window.visible or _is_transition_renderable(window))

        if app is not None:
            self._clear_occluded_window_hovers_for_pointer(getattr(app, "logical_pointer_pos", None))

        hint_window = None
        if app is not None and hasattr(app, "focus_visualizer"):
            resolve_hint_window = getattr(app.focus_visualizer, "focused_hint_window", None)
            if callable(resolve_hint_window):
                hint_window = resolve_hint_window()

        # The drop-target hint is painted FIRST, under every window: the preview has
        # already moved the peers away, so the target area is empty space the hint can
        # fill. It dies with the gesture (the tiler clears it on drag end).
        if self._drag_window is not None and app is not None:
            tiling = getattr(app, "window_tiling", None)
            read_indicator = getattr(tiling, "drag_drop_indicator", None) if tiling is not None else None
            indicator = read_indicator() if callable(read_indicator) else None
            if indicator is not None:
                self._draw_drop_indicator(
                    surface,
                    indicator.rect,
                    theme,
                    inset_edge=getattr(indicator, "inset_edge", None),
                    inset_px=int(getattr(indicator, "inset_px", 0)),
                )

        # Draw window children in child z-order, but defer any window that is
        # currently playing a visibility (show/hide) transition so it renders
        # *on top*. While hiding, a window is lowered to the back of the z-order
        # before its fade/shrink animation plays; without this deferral the
        # animation would be drawn behind peers (e.g. a large backdrop window)
        # that sit above it. Transitioning windows keep their relative z-order
        # among themselves.
        deferred_transition_windows: list[UiNode] = []
        for child in self.children:
            if not self._is_window_like(child):
                continue
            if not _should_draw_window(child):
                continue
            if _is_transition_renderable(child):
                deferred_transition_windows.append(child)
                continue
            child.draw(surface, theme)
            if app is not None and child.visible and (hint_window is None or child is hint_window):
                app.focus_visualizer.draw_hint_for_window(surface, theme, child)

        for child in deferred_transition_windows:
            child.draw(surface, theme)
            if app is not None and child.visible and (hint_window is None or child is hint_window):
                app.focus_visualizer.draw_hint_for_window(surface, theme, child)
