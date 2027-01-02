"""Window tiling geometry/chrome-metrics mixin for WindowLayoutHandler:
chrome resolution, work-area geometry, drag clamping, window measurement.
"""
from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from pygame import Rect

if TYPE_CHECKING:
    from ..app.gui_application import GuiApplication
    from ..controls.chrome.window_control import WindowControl
    from .window_layout_models import _SceneSnapshot


class _WindowLayoutGeometryMixin:
    """Chrome metrics, work-area geometry, clamping and window measurement
    (mixin for WindowLayoutHandler)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # WindowLayoutHandler owns the runtime attributes.
        app: GuiApplication
        padding: int
        avoid_task_panel: bool

        def _scene_snapshot(self) -> _SceneSnapshot: ...

    def _chrome_scale(self) -> float:
        """The session's display scale -- tiler chrome metrics are design pixels.

        The work-area padding, row gap and the seam/edge gesture pads are authored
        in design pixels; on a scaled session they must resolve with the theme's
        display scale or the layout and gesture reach shrink relatively (the
        insert-row hint painted at half size and settled at the wrong offset).
        Stub apps without a theme (test fixtures) read 1.0 -- identity, so the
        byte-identical layout the tiler tests pin is unchanged.
        """
        theme = getattr(getattr(self, "app", None), "theme", None)
        scale = getattr(theme, "display_scale", 1.0)
        return float(scale) if isinstance(scale, (int, float)) else 1.0

    def _chrome(self, metric: int) -> int:
        """Resolve a design-pixel chrome metric for the session's display scale."""
        return round(float(metric) * self._chrome_scale())

    def _work_area_rect(self, snapshot: _SceneSnapshot | None = None) -> Rect:
        if snapshot is None:
            snapshot = self._scene_snapshot()
        bounded_area_rect = getattr(self.app, "bounded_area_rect", None)
        if callable(bounded_area_rect):
            rect = Rect(bounded_area_rect())
        else:
            rect = self._work_area_rect_without_bounds(snapshot)
        rect.inflate_ip(-(self._chrome(self.padding) * 2), -(self._chrome(self.padding) * 2))
        return rect

    def _work_area_rect_without_bounds(self, snapshot: _SceneSnapshot) -> Rect:
        """Fallback work area for environments without ``bounded_area_rect``."""
        rect = Rect(self.app.surface.get_rect())
        if snapshot.chrome_top > int(rect.top):
            rect.top = int(snapshot.chrome_top)
        panel = snapshot.task_panel
        if self.avoid_task_panel and panel is not None and panel.top < rect.bottom:
            rect.height = max(0, panel.top - rect.top)
        return rect

    def _fallback_clamp_target(
        self,
        window: WindowControl,
        target_x: int,
        target_y: int,
        snapshot: _SceneSnapshot | None = None,
    ) -> tuple[int, int]:
        if snapshot is None:
            snapshot = self._scene_snapshot()
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        surface = getattr(self.app, "surface", None)
        if surface is None:
            return (int(target_x), int(target_y))

        screen_rect = surface.get_rect()
        min_left = int(screen_rect.left)
        max_left = int(screen_rect.right - rect.width)
        top_limit = max(int(screen_rect.top), int(snapshot.chrome_top))
        max_top = int(screen_rect.bottom - rect.height)

        clamped_x = int(target_x)
        clamped_y = int(target_y)
        clamped_x = min_left if max_left < min_left else max(min_left, min(clamped_x, max_left))
        clamped_y = top_limit if max_top < top_limit else max(top_limit, min(clamped_y, max_top))
        return (int(clamped_x), int(clamped_y))

    def _clamp_target(
        self,
        window: WindowControl,
        target_x: int,
        target_y: int,
        snapshot: _SceneSnapshot | None = None,
    ) -> tuple[int, int]:
        parent = getattr(window, "parent", None)
        clamp_fn = getattr(parent, "_clamp_window_drag_target", None)
        if callable(clamp_fn):
            # The parent owns the real draggable bounds; if it cannot answer,
            # fall back to the screen clamp below.
            with contextlib.suppress(Exception):
                x, y = clamp_fn(window, int(target_x), int(target_y), self.app)
                return (int(x), int(y))
        return self._fallback_clamp_target(window, int(target_x), int(target_y), snapshot)

    @staticmethod
    def _set_window_tiling_target(window: WindowControl, target_x: int, target_y: int) -> None:
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        window._window_tiling_target_rect = Rect(
            int(target_x), int(target_y), int(rect.width), int(rect.height)
        )

    @staticmethod
    def _full_window_rect(window: WindowControl) -> Rect:
        """On-screen geometry: render zoom applied, natural rect untouched."""
        display = getattr(window, "display_rect", None)
        if isinstance(display, Rect):
            return Rect(display)
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        zoom = float(getattr(window, "zoom", 1.0) or 1.0)
        if abs(zoom - 1.0) > 1e-6:
            return Rect(
                int(rect.x),
                int(rect.y),
                max(1, round(int(rect.width) * zoom)),
                max(1, round(int(rect.height) * zoom)),
            )
        return Rect(rect.x, rect.y, rect.width, rect.height)

    def _natural_size(self, window: WindowControl) -> tuple[int, int]:
        """The window's unscaled size: packing never sees the zoomed rect.

        Windows keep their natural rect and carry the scale in ``zoom``, so the
        rect (not ``display_rect``) is the natural size. Cache it on the window
        so a solve never re-measures the subtree.
        """
        natural = getattr(window, "_window_layout_natural_size", None)
        if natural is None:
            rect = Rect(getattr(window, "rect", Rect(0, 0, 1, 1)))
            natural = (max(1, int(rect.width)), max(1, int(rect.height)))
            window._window_layout_natural_size = natural
        return int(natural[0]), int(natural[1])

    def _natural_rect(self, window: WindowControl) -> Rect:
        """Live position with the window's natural (unzoomed) size."""
        rect = self._full_window_rect(window)
        width, height = self._natural_size(window)
        return Rect(int(rect.x), int(rect.y), width, height)

    def _layout_rects(self, windows: list[WindowControl]) -> dict[WindowControl, Rect]:
        """Committed layout rect per window: what the user currently sees."""
        return {window: self._layout_reference_rect(window) for window in windows}

    @staticmethod
    def _is_mid_animation(window: WindowControl) -> bool:
        """True while a layout tween *or* a visibility transition is running.

        Both mechanisms leave the live rect in flight while the committed target
        stays stable, and they are independent: a fade does not set the tiling
        flag, and a tile tween does not start a transition.
        """
        if bool(getattr(window, "_window_tiling_animating", False)):
            return True
        checker = getattr(window, "is_visibility_transition_active", None)
        if callable(checker):
            return bool(checker())
        return False

    @staticmethod
    def _layout_reference_rect(window: WindowControl) -> Rect:
        """Return the window's committed position for reasoning about layout.

        While a window is mid-animation its live rect is in flight, so the
        committed target is used instead; once settled the live rect *is* the
        committed position. A window that was dragged away from its old target
        therefore reports where it actually is.
        """
        current = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        target = getattr(window, "_window_tiling_target_rect", None)
        if isinstance(target, Rect) and _WindowLayoutGeometryMixin._is_mid_animation(window):
            return Rect(target)
        return current
