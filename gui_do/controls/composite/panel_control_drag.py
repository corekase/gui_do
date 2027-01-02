"""Panel control drag mixin: titlebar window dragging, drag clamping,
shear suppression and tiling preview/cancel plumbing.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, cast

from pygame import Rect

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ..base.ui_node import UiNode
    from ..chrome.window_control import WindowControl


class _PanelControlDragMixin:
    """Window drag gestures and tiling preview plumbing
    (mixin for PanelControl)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # PanelControl owns the runtime attributes.
        _drag_window: WindowControl | None
        _drag_last_pos: tuple[int, int] | None
        _drag_offset: tuple[int, int] | None
        _drag_moved: bool | None
        _drag_raised: bool
        _drag_pointer_sync_pending: bool
        _drag_blocked_last: bool
        _drag_shear_gutter_px: int

    def end_window_drag(
        self, app: GuiApplication | None = None, *, release_pos: tuple[int, int] | None = None
    ) -> bool:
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
                        arrange_drop(
                            dragged_window, drag_end_pos, promoted_windows=(dragged_window,)
                        )
                    except TypeError:
                        arrange_drop(dragged_window, drag_end_pos)
                elif callable(tile_windows):
                    tile_windows()
        return True

    def _window_drag_limits(
        self, window: UiNode, app: GuiApplication
    ) -> tuple[int, int, int, int] | None:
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
        window: WindowControl,
        attempted_dx: int,
        attempted_dy: int,
        applied_dx: int,
        applied_dy: int,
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

    def _clamp_window_drag_target(
        self, window: UiNode, target_x: int, target_y: int, app: GuiApplication
    ) -> tuple[int, int]:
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
        if not (
            hasattr(app, "set_logical_pointer_position")
            and callable(app.set_logical_pointer_position)
        ):
            return
        app.set_logical_pointer_position(
            (int(pointer_pos[0]), int(pointer_pos[1])), apply_constraints=False
        )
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
        win._window_tiling_target_rect = Rect(
            int(rect.x), int(rect.y), int(rect.width), int(rect.height)
        )

    def _preview_window_tiling_during_drag(
        self, window: UiNode, pointer_pos: tuple[int, int] | None, app: GuiApplication
    ) -> None:
        """Live-reflow the non-dragged windows toward the drop slot under the pointer."""
        if app is None or window is None or not (
            isinstance(pointer_pos, tuple) and len(pointer_pos) == 2
        ):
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
