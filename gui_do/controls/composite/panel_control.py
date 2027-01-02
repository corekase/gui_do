from __future__ import annotations

from typing import TYPE_CHECKING, cast

from pygame import Rect

from ..base.ui_node import ControlContainer, UiNode
from .panel_control_drag import _PanelControlDragMixin
from .panel_control_painting import _PanelControlPaintingMixin
from .panel_control_windows import _PanelControlWindowsMixin

if TYPE_CHECKING:
    import pygame

    from ...app.gui_application import GuiApplication
    from ...events.gui_event import GuiEvent
    from ...graphics.built_in_factory import InteractiveVisuals
    from ...layout.constraint_layout import ConstraintLayout
    from ...theme.color_theme import Theme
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


class PanelControl(
    _PanelControlDragMixin,
    _PanelControlWindowsMixin,
    _PanelControlPaintingMixin,
    UiNode,
    ControlContainer,
):
    """Container control that owns child controls."""

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        draw_background: bool = True,
        constraints: ConstraintLayout | None = None,
    ) -> None:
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

    def _mark_constraints_dirty(self) -> None:
        self._constraints_dirty = self.constraints is not None

    def _apply_constraints_if_dirty(self) -> None:
        if not self._constraints_dirty or self.constraints is None:
            return
        self.constraints.apply(self.rect)
        self._constraints_dirty = False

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
            if child.visible or bool(
                getattr(child, "is_visibility_transition_active", lambda: False)()
            ):
                child.update(dt_seconds)

    def on_event_capture(
        self, event: GuiEvent, app: GuiApplication, theme: Theme | None = None
    ) -> bool:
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
        if not drag_pointer_event and self._consume_pointer_for_top_task_panel(
            event, app, theme=theme
        ):
            return True

        # A fresh pointer press of any button starts a new gesture: drop any
        # stale release latch from a press whose release never arrived.
        if event.is_mouse_down():
            self._swallowed_click_button = None

        if self._drag_window is None and (
            event.is_mouse_motion() or event.is_mouse_down(1) or event.is_mouse_up(1)
        ):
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
                clamped_x, clamped_y = self._clamp_window_drag_target(
                    self._drag_window, target_x, target_y, app
                )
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
                clamped_x, clamped_y = self._clamp_window_drag_target(
                    self._drag_window, target_x, target_y, app
                )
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
            was_relative_capture = bool(
                pointer_capture_owned and app.pointer_capture.use_relative_motion
            )
            # Capture the pending-sync flag BEFORE end_window_drag clears it,
            # otherwise the sync decision below can never observe it.
            pending_pointer_sync = self._drag_pointer_sync_pending
            self.end_window_drag(app, release_pos=raw)
            if was_relative_capture:
                logical_pointer = getattr(app, "logical_pointer_pos", None)
                raw_pointer = (
                    event.raw_pos
                    if isinstance(event.raw_pos, tuple) and len(event.raw_pos) == 2
                    else raw
                )
                if (
                    pending_pointer_sync
                    or not (isinstance(logical_pointer, tuple) and len(logical_pointer) == 2)
                    or not (isinstance(raw_pointer, tuple) and len(raw_pointer) == 2)
                    or (
                        (int(logical_pointer[0]), int(logical_pointer[1]))
                        != (int(raw_pointer[0]), int(raw_pointer[1]))
                    )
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
                        app.pointer_capture.begin(
                            window.control_id, app.surface.get_rect(), use_relative_motion=True
                        )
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

    def handle_event(
        self, event: GuiEvent, app: GuiApplication, theme: Theme | None = None
    ) -> bool:
        if self._consume_pointer_for_top_task_panel(event, app, theme=theme):
            return True
        return self._dispatch_children(event, app, reverse=True, theme=theme)

    def on_event_bubble(
        self, event: GuiEvent, app: GuiApplication, theme: Theme | None = None
    ) -> bool:
        if self._consume_pointer_for_top_task_panel(event, app, theme=theme):
            return True
        return self._dispatch_children(event, app, reverse=True, theme=theme)

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        self.draw_screen_phase(surface, theme)
        self.draw_window_phase(surface, theme)
