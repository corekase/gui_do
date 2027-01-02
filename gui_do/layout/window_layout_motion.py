"""Window tiling motion mixin for WindowLayoutHandler: placement tweens,
zoom animation, drag-grab resizing and motion cancellation.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import Rect

if TYPE_CHECKING:
    from collections.abc import Callable

    from ..app.gui_application import GuiApplication
    from ..controls.chrome.window_control import WindowControl


class _WindowLayoutMotionMixin:
    """Placement tweens and window motion state (mixin for WindowLayoutHandler)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # WindowLayoutHandler owns the runtime attributes.
        app: GuiApplication
        _clock: Callable[[], float]

        def _natural_size(self, window: WindowControl) -> tuple[int, int]: ...

    def _animate_window_to(
        self, window: WindowControl, target_x: int, target_y: int, *, duration: float
    ) -> None:
        current = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        start_x, start_y = int(current.x), int(current.y)
        end_x, end_y = int(target_x), int(target_y)
        if (start_x, start_y) == (end_x, end_y):
            window._window_tiling_animating = False
            return

        tweens = getattr(self.app, "tweens", None)
        if duration <= 0.0 or tweens is None or not hasattr(tweens, "tween_fn"):
            self._apply_placement_now(window, end_x, end_y)
            return

        tag = f"window_tiling:{id(window)}"
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(tag)
        window._window_tiling_animating = True
        # Position-only motion: any superseded size tween is gone, so return to
        # the native zoom draw.
        self._clear_zoom_animation_state(window)
        self._note_animation_started(window, duration)

        last = [start_x, start_y]

        def _apply(t: float) -> None:
            next_x = round(start_x + ((end_x - start_x) * float(t)))
            next_y = round(start_y + ((end_y - start_y) * float(t)))
            dx = int(next_x - last[0])
            dy = int(next_y - last[1])
            if dx != 0 or dy != 0:
                window.move_by(dx, dy)
                last[0], last[1] = next_x, next_y

        def _finish() -> None:
            window._window_tiling_animating = False
            self._clear_animation_deadline(window)

        try:
            handle = tweens.tween_fn(
                float(duration), _apply, easing="ease_in_out", on_complete=_finish, tag=tag
            )
        except Exception:
            handle = None

        queued = handle is not None
        if queued and hasattr(handle, "is_complete"):
            try:
                queued = not bool(handle.is_complete)
            except Exception:
                queued = True
        if not queued:
            # The scheduler did not queue the motion: land on the target now.
            self._apply_placement_now(window, end_x, end_y)

    def _animate_window_zoom_only(
        self, window: WindowControl, target_zoom: float, *, duration: float = 0.12
    ) -> None:
        """Ease the render zoom and leave the position alone.

        The drag preview needs this: the dragged window follows the pointer, so a position tween
        toward a stale rect fights the drag. Every motion moved the window and the tween pulled it
        back to where the fit was computed, which accumulated into the window walking off screen.
        """
        start_zoom = float(getattr(window, "zoom", 1.0) or 1.0)
        target = float(target_zoom)
        if abs(start_zoom - target) < 1e-6:
            return
        tweens = getattr(self.app, "tweens", None)
        if duration <= 0.0 or tweens is None or not hasattr(tweens, "tween_fn"):
            self._set_window_zoom(window, target)
            return
        tag = f"window_zoom_preview:{id(window)}"
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(tag)

        def _apply(t: float) -> None:
            self._set_window_zoom(window, start_zoom + (target - start_zoom) * float(t))

        def _finish(_handle: object = None) -> None:
            self._set_window_zoom(window, target)

        try:
            tweens.tween_fn(
                float(duration), _apply, easing="ease_in_out", on_complete=_finish, tag=tag
            )
        except Exception:
            self._set_window_zoom(window, target)

    def _animate_window_scale_and_move(
        self,
        window: WindowControl,
        target_x: int,
        target_y: int,
        target_zoom: float,
        *,
        duration: float,
        warm_at: float = 0.75,
    ) -> None:
        """Grow/shrink to *target_zoom* while gliding to the target position.

        Two tweens run in parallel with the same easing and duration: one for
        the render zoom, one for the rect position. Because both interpolate on
        the same curve, the window's *displayed* center moves linearly from its
        start center to the target center while its box scales -- the grow/
        shrink-from-center feel, with the position math left to the mover.

        Both tweens share the tiling tag, so cancelling layout motion (a drag
        grabbing the window) stops the size animation with it.
        """
        tweens = getattr(self.app, "tweens", None)
        tag = f"window_tiling:{id(window)}"
        if duration <= 0.0 or tweens is None or not hasattr(tweens, "tween_fn"):
            self._set_window_zoom(window, float(target_zoom))
            self._apply_placement_now(window, target_x, target_y)
            return

        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(tag)
            # The drag-preview zoom tween must not survive the commit: left running it
            # keeps driving the window toward the preview scale and fights the committed
            # placement (an immediate commit landed the window at the preview zoom
            # instead of the committed one).
            cancel_for_tag(f"window_zoom_preview:{id(window)}")

        start_rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        start_zoom = float(getattr(window, "zoom", 1.0) or 1.0)
        if not bool(getattr(window, "_window_zoom_animating", False)):
            # Freeze the render reference at the tween's start scale so the
            # window can keep drawing with visuals cached at rest.
            window._window_zoom_animation_reference = start_zoom
            window._zoom_canvas_token = None
        window._window_zoom_animation_target = float(target_zoom)
        window._window_zoom_warm_at = float(warm_at)
        move_by = getattr(window, "move_by", None)
        last = [int(start_rect.x), int(start_rect.y)]
        last_zoom = [start_zoom]
        finished = [False]
        window._window_tiling_animating = True
        # Tell the window to draw from a natural-size buffer while the scale is
        # changing; per-frame re-rasterisation of its controls is the hot spot.
        window._window_zoom_animating = True
        self._note_animation_started(window, duration)

        def _shift(dx: int, dy: int) -> None:
            if (dx != 0 or dy != 0) and callable(move_by):
                move_by(dx, dy)

        # The window draws at its rect's origin scaled by the zoom, so the *visible* box's centre
        # sits half a scaling-inset away from the rect's centre. Interpolating the rect alone made
        # the visible box travel a parallel path (up to half a window away) and only meet its slot
        # at the end. Interpolate the visible centre instead and derive the rect from it.
        natural_size = self._natural_size(window)
        natural_w = max(1, int(natural_size[0] if natural_size else start_rect.width))
        natural_h = max(1, int(natural_size[1] if natural_size else start_rect.height))
        centre_start_x = start_rect.x + natural_w * start_zoom / 2.0
        natural_centre_y = start_rect.y + natural_h * start_zoom / 2.0
        centre_end_x = int(target_x) + natural_w * float(target_zoom) / 2.0
        centre_end_y = int(target_y) + natural_h * float(target_zoom) / 2.0

        def _apply_position(t: float) -> None:
            zoom_now = start_zoom + ((float(target_zoom) - start_zoom) * float(t))
            centre_x = centre_start_x + ((centre_end_x - centre_start_x) * float(t))
            centre_y = natural_centre_y + ((centre_end_y - natural_centre_y) * float(t))
            next_x = round(centre_x - (natural_w * zoom_now) / 2.0)
            next_y = round(centre_y - (natural_h * zoom_now) / 2.0)
            dx = int(next_x - last[0])
            dy = int(next_y - last[1])
            if dx != 0 or dy != 0:
                _shift(dx, dy)
                last[0], last[1] = next_x, next_y

        def _apply_zoom(t: float) -> None:
            zoom = start_zoom + ((float(target_zoom) - start_zoom) * float(t))
            if abs(zoom - last_zoom[0]) > 1e-6:
                self._set_window_zoom(window, zoom)
                last_zoom[0] = zoom

        def _finish() -> None:
            if finished[0]:
                return
            finished[0] = True
            self._set_window_zoom(window, float(target_zoom))
            rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
            _shift(int(target_x) - int(rect.x), int(target_y) - int(rect.y))
            window._window_tiling_animating = False
            self._clear_zoom_animation_state(window)
            self._clear_animation_deadline(window)

        queued_any = False
        for apply_fn in (_apply_position, _apply_zoom):
            try:
                handle = tweens.tween_fn(
                    float(duration),
                    apply_fn,
                    easing="ease_in_out",
                    on_complete=_finish,
                    tag=tag,
                )
            except Exception:
                handle = None
            queued = handle is not None
            if queued and hasattr(handle, "is_complete"):
                try:
                    queued = not bool(handle.is_complete)
                except Exception:
                    queued = True
            queued_any = queued_any or queued
        if not queued_any:
            self._set_window_zoom(window, float(target_zoom))
            self._apply_placement_now(window, target_x, target_y)

    def _apply_placement_now(self, window: WindowControl, target_x: int, target_y: int) -> None:
        """Move a window onto ``(target_x, target_y)`` without animating.

        Any in-flight tiling tween for the window is cancelled first: a pending
        tween would otherwise keep driving the window along its old path after
        the snap (e.g. an immediate re-tile during an animation).
        """
        self._cancel_window_motion(window)
        current = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        window._window_tiling_animating = False
        dx = int(target_x) - int(current.x)
        dy = int(target_y) - int(current.y)
        if dx != 0 or dy != 0:
            window.move_by(dx, dy)

    @staticmethod
    def _clear_zoom_animation_state(window: WindowControl) -> None:
        """Return a window to the crisp native zoom draw."""
        window._window_zoom_animating = False
        window._window_zoom_animation_reference = None
        window._window_zoom_animation_target = None
        window._window_zoom_warm_at = None
        window._zoom_canvas_token = None

    def _note_animation_started(self, window: WindowControl, duration: float) -> None:
        """Remember when this window's current layout tween will finish."""
        if duration > 0.0:
            window._window_tiling_animation_deadline = float(self._clock()) + float(duration)
        else:
            window._window_tiling_animation_deadline = None

    def _remaining_animation_seconds(self, window: WindowControl) -> float | None:
        """Remaining time of the in-flight tween, or None when none is running.

        A relayout retargets an animating window instead of restarting the full
        duration: the new tween reuses the time left on the original one, so
        repeated solves cannot stretch the animation or snap it to the end.
        """
        if not (
            bool(getattr(window, "_window_tiling_animating", False))
            or bool(getattr(window, "_window_zoom_animating", False))
        ):
            return None
        deadline = getattr(window, "_window_tiling_animation_deadline", None)
        if not isinstance(deadline, (int, float)):
            return None
        remaining = float(deadline) - float(self._clock())
        if remaining <= 1e-4:
            return None
        return remaining

    @staticmethod
    def _clear_animation_deadline(window: WindowControl) -> None:
        window._window_tiling_animation_deadline = None

    def _cancel_window_motion(self, window: WindowControl) -> None:
        tweens = getattr(self.app, "tweens", None)
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(f"window_tiling:{id(window)}")
            cancel_for_tag(f"window_zoom_preview:{id(window)}")
        # A cancelled size tween leaves the live scale where it stopped; draw it
        # natively again rather than through the animation buffer.
        self._clear_zoom_animation_state(window)
        self._clear_animation_deadline(window)

    @staticmethod
    def _set_window_zoom(window: WindowControl, zoom: float) -> None:
        """Set the render zoom; the window keeps its natural size and contents."""
        current = float(getattr(window, "zoom", 1.0) or 1.0)
        if abs(current - float(zoom)) < 1e-6:
            return
        window.zoom = float(zoom)
        invalidate = getattr(window, "invalidate", None)
        if callable(invalidate):
            invalidate()

    def _resize_dragged_at_grab(self, window: WindowControl, target_zoom: float) -> None:
        """Scale the dragged window about the point the user is holding.

        ``display_rect`` is anchored at the window's top-left, so a plain zoom change moves the
        grabbed titlebar point (and, with it, everything the user is aiming with). Holding the grab
        fraction still under the pointer keeps the title where the hand is while the box takes the
        size the solution will give it.
        """
        current = float(getattr(window, "zoom", 1.0) or 1.0)
        if abs(current - float(target_zoom)) < 1e-4:
            return
        fraction = getattr(window, "_drag_grab_fraction", None)
        pointer = getattr(window, "_drag_grab_pointer", None)
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        self._set_window_zoom(window, float(target_zoom))
        if not (fraction and pointer) or rect.width <= 0 or rect.height <= 0:
            return
        move_by = getattr(window, "move_by", None)
        if not callable(move_by):
            return
        target_left = float(pointer[0]) - float(fraction[0]) * rect.width * float(target_zoom)
        target_top = float(pointer[1]) - float(fraction[1]) * rect.height * float(target_zoom)
        # Keep the re-anchor inside the drag bounds: the panel clamps the window to the
        # bounded area, so an unclamped re-anchor at an edge fought the clamp every frame
        # -- the window bounced off the edge and the grabbed point slid off the titlebar.
        # The same rect the panel's limits read, sized at the target zoom so both writers
        # settle on the same edge.
        bounds = getattr(self.app, "bounded_area_rect", None)
        if callable(bounds):
            area = Rect(bounds())
            drawn_w = max(1, round(rect.width * float(target_zoom)))
            drawn_h = max(1, round(rect.height * float(target_zoom)))
            target_left = min(
                max(target_left, float(area.left)),
                float(max(area.left, area.right - drawn_w)),
            )
            target_top = min(
                max(target_top, float(area.top)),
                float(max(area.top, area.bottom - drawn_h)),
            )
        move_by(round(target_left - rect.left), round(target_top - rect.top))

    def _animate_dragged_zoom_at_grab(
        self, window: WindowControl, target_zoom: float, *, duration: float = 0.14
    ) -> None:
        """Ease the dragged window to a new preview scale, keeping the grab under the pointer.

        ``_resize_dragged_at_grab`` is an instant set, so calling it once per preview change made
        the window jump between sizes. The tween drives that same resize every frame, which gives
        a smooth scale *and* keeps the grabbed point fixed while it interpolates.
        """
        start = float(getattr(window, "zoom", 1.0) or 1.0)
        target = float(target_zoom)
        if abs(start - target) < 1e-4:
            return
        tweens = getattr(self.app, "tweens", None)
        tag = f"window_zoom_preview:{id(window)}"
        if duration <= 0.0 or tweens is None or not hasattr(tweens, "tween_fn"):
            self._resize_dragged_at_grab(window, target)
            return
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(tag)

        def _apply(t: float) -> None:
            self._resize_dragged_at_grab(window, start + (target - start) * float(t))

        def _finish(_handle: object = None) -> None:
            self._resize_dragged_at_grab(window, target)

        try:
            tweens.tween_fn(
                float(duration), _apply, easing="ease_in_out", on_complete=_finish, tag=tag
            )
        except Exception:
            self._resize_dragged_at_grab(window, target)
