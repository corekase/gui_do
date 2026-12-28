from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any, TYPE_CHECKING

import pygame

from ..layout.window_layout_handler import WINDOW_TILING_ANIMATION_DURATION_SECONDS
from .frame_quality import current_animation_quality
from .window_effect_scratch_pad import WindowEffectScratchPad

if TYPE_CHECKING:
    from ..theme.color_theme import ColorTheme


class WindowVisibilityTransitionController:
    """Animate window hide/show using a shared promoted surface pool.

    The controller captures a fresh local snapshot every frame so live window
    content can continue updating during the transition.
    """

    _BUFFER_SLOT = "window_effect_buffer"
    _SCALED_SLOT = "window_effect_visibility_scaled"

    def __init__(self, window: Any) -> None:
        self.window = window
        self.base_duration_seconds = WINDOW_TILING_ANIMATION_DURATION_SECONDS
        self._pool_acquired = False
        self._acquire_surface_pool()

        initial_progress = 1.0 if bool(getattr(window, "visible", True)) else 0.0
        self._active = False
        self._start_progress = initial_progress
        self._target_progress = initial_progress
        self._elapsed_seconds = 0.0
        self._duration_seconds = 0.0
        self._start_center = (0.0, 0.0)
        self._target_center = (0.0, 0.0)
        self._render_size = (1, 1)
        self._track_window_tiling_target = False
        self._frozen_tiling_target_center: tuple[float, float] | None = None
        self._transition_mode = "hide_show"
        self._post_transition_tile_app: object = None
        self._post_transition_tile_pending = False
        #: One-shot callback run after the post-transition tiling solve.
        self.on_transition_complete = None

    @property
    def buffer(self) -> pygame.Surface | None:
        return WindowEffectScratchPad.get_surface(self._BUFFER_SLOT)

    @buffer.setter
    def buffer(self, value: pygame.Surface | None) -> None:
        WindowEffectScratchPad.set_surface(self._BUFFER_SLOT, value)

    @property
    def _buffer_size(self) -> tuple[int, int]:
        return WindowEffectScratchPad.get_size(self._BUFFER_SLOT)

    @property
    def scaled_buffer(self) -> pygame.Surface | None:
        return WindowEffectScratchPad.get_surface(self._SCALED_SLOT)

    @scaled_buffer.setter
    def scaled_buffer(self, value: pygame.Surface | None) -> None:
        WindowEffectScratchPad.set_surface(self._SCALED_SLOT, value)

    @property
    def _scaled_size(self) -> tuple[int, int]:
        return WindowEffectScratchPad.get_size(self._SCALED_SLOT)

    def _acquire_surface_pool(self) -> None:
        if self._pool_acquired:
            return
        WindowEffectScratchPad.acquire()
        self._pool_acquired = True

    def _release_surface_pool(self) -> None:
        if not self._pool_acquired:
            return
        WindowEffectScratchPad.release()
        self._pool_acquired = False

    @classmethod
    def dispose_shared_pool(cls) -> None:
        WindowEffectScratchPad.dispose_all()

    @staticmethod
    def _smoothstep(value: float) -> float:
        t = max(0.0, min(1.0, float(value)))
        return t * t * (3.0 - (2.0 * t))

    def is_active(self) -> bool:
        return bool(self._active)

    def progress(self) -> float:
        if not self._active or self._duration_seconds <= 1e-9:
            return float(self._target_progress)
        blend = self._smoothstep(self._elapsed_seconds / self._duration_seconds)
        return self._start_progress + ((self._target_progress - self._start_progress) * blend)

    def should_render(self) -> bool:
        if self._active:
            return True
        if bool(getattr(self.window, "visible", False)):
            return False
        return self.progress() > 1e-3

    def _current_center(self) -> tuple[float, float]:
        target_center = self._resolved_target_center()
        if not self._active or self._duration_seconds <= 1e-9:
            return target_center
        blend = self._smoothstep(self._elapsed_seconds / self._duration_seconds)
        return (
            self._start_center[0] + ((target_center[0] - self._start_center[0]) * blend),
            self._start_center[1] + ((target_center[1] - self._start_center[1]) * blend),
        )

    def _window_display_center(self) -> tuple[float, float]:
        """Center of the window as actually drawn (render zoom applied)."""
        rect = pygame.Rect(self.window.rect)
        zoom = float(getattr(self.window, "zoom", 1.0) or 1.0)
        return (
            float(rect.x) + (rect.width * zoom) / 2.0,
            float(rect.y) + (rect.height * zoom) / 2.0,
        )

    def _target_render_zoom(self) -> float:
        target = getattr(self.window, "_window_zoom_animation_target", None)
        if isinstance(target, (int, float)) and float(target) > 0.0:
            return float(target)
        return float(getattr(self.window, "zoom", 1.0) or 1.0)

    def _resolved_window_tiling_target_center(self) -> tuple[float, float] | None:
        rect = getattr(self.window, "_window_tiling_target_rect", None)
        if isinstance(rect, pygame.Rect):
            zoom = self._target_render_zoom()
            return (
                float(rect.x) + (rect.width * zoom) / 2.0,
                float(rect.y) + (rect.height * zoom) / 2.0,
            )
        return None

    def _resolved_target_center(self) -> tuple[float, float]:
        if self._track_window_tiling_target:
            # A relayout may move the window while its show fade is still
            # running; follow the live tiling target instead of the center
            # frozen at fade start, or the fading window paints at its old slot
            # and overlaps the new layout.
            live_target = self._resolved_window_tiling_target_center()
            frozen = self._frozen_tiling_target_center
            if live_target is not None:
                if (
                    frozen is None
                    or abs(live_target[0] - frozen[0]) > 1
                    or abs(live_target[1] - frozen[1]) > 1
                ):
                    self._frozen_tiling_target_center = live_target
                    # Jump the fade to the new slot instead of sweeping its
                    # center across peers; the window is still fading/growing
                    # there, so the retarget does not read as a flicker the way
                    # a full-opacity window sliding over another would.
                    self._start_center = live_target
                    return live_target
                return frozen
            if frozen is not None:
                return frozen
            return self._window_display_center()
        return self._target_center

    @staticmethod
    def _resolve_anchor_rect(app: object, binding: object) -> pygame.Rect | None:
        if app is None or binding is None:
            return None
        control_id = str(getattr(binding, "task_panel_toggle_button_id", "")).strip()
        if not control_id:
            return None
        find = getattr(app, "find", None)
        if not callable(find):
            return None
        node = find(control_id)
        rect = getattr(node, "rect", None)
        if not isinstance(rect, pygame.Rect):
            return None
        return pygame.Rect(rect)

    @staticmethod
    def _window_layout_active(app: object) -> bool:
        """True when windows are positioned by the tiling layout."""
        for name in ("is_window_layout_enabled", "is_window_tiling_enabled"):
            checker = getattr(app, name, None)
            if callable(checker):
                try:
                    return bool(checker())
                except Exception:
                    return False
        return False

    def begin_transition(
        self, visible: bool, *, app: object = None, binding: object = None, mode: str = "hide_show"
    ) -> None:
        target_progress = 1.0 if bool(visible) else 0.0
        transition_mode = str(mode).strip().lower()
        if transition_mode not in {"hide_show", "grow_shrink"}:
            transition_mode = "hide_show"
        self._transition_mode = transition_mode
        current_progress = self.progress()
        current_center = (
            self._current_center() if self._active else self._window_display_center()
        )
        current_rect = pygame.Rect(self.window.rect)
        target_center = current_center
        if transition_mode == "grow_shrink":
            start_center = current_center
            self._track_window_tiling_target = False
            self._frozen_tiling_target_center = None
        else:
            # In a tiled desktop the window must grow/fade *inside its solved
            # slot*. Animating from the task bar button sweeps the window across
            # its peers and reads as a layout overlap while other windows are
            # already settled. The anchor motion is kept for un-tiled layouts.
            tiled = self._window_layout_active(app)
            target_center_rect = None if tiled else self._resolve_anchor_rect(app, binding)
            if bool(visible):
                target_center = self._resolved_window_tiling_target_center() or (
                    float(current_rect.center[0]),
                    float(current_rect.center[1]),
                )
                if tiled:
                    start_center = target_center
                else:
                    start_center = (
                        (
                            float(target_center_rect.center[0]),
                            float(target_center_rect.center[1]),
                        )
                        if target_center_rect is not None
                        else target_center
                    )
                if self._active:
                    start_center = current_center
                self._track_window_tiling_target = True
                self._frozen_tiling_target_center = (
                    float(target_center[0]),
                    float(target_center[1]),
                )
            else:
                start_center = current_center
                self._track_window_tiling_target = False
                self._frozen_tiling_target_center = None
                if tiled:
                    target_center = current_center
                elif target_center_rect is not None:
                    target_center = (
                        float(target_center_rect.centerx),
                        float(target_center_rect.centery),
                    )

        duration = self.base_duration_seconds
        if self._active:
            reversing = abs(target_progress - self._target_progress) > 1e-6
            if reversing:
                # Reverse timing uses elapsed time (inverse of remaining) so a
                # near-complete leg does not snap back unnaturally fast.
                duration = self._elapsed_seconds
            else:
                duration = self._duration_seconds - self._elapsed_seconds
        if duration <= 1e-6:
            duration = self.base_duration_seconds

        self._render_size = (max(1, int(current_rect.width)), max(1, int(current_rect.height)))
        self._start_progress = float(current_progress)
        self._target_progress = float(target_progress)
        self._start_center = (float(start_center[0]), float(start_center[1]))
        self._target_center = (float(target_center[0]), float(target_center[1]))
        self._elapsed_seconds = 0.0
        self._duration_seconds = float(duration)
        self._active = abs(self._target_progress - self._start_progress) > 1e-6
        tile_windows = getattr(app, "tile_windows", None) if app is not None else None
        if callable(tile_windows):
            self._post_transition_tile_app = app
            self._post_transition_tile_pending = True
        else:
            self._post_transition_tile_app = None
            self._post_transition_tile_pending = False

    def _issue_post_transition_tile(self) -> None:
        if not self._post_transition_tile_pending:
            return
        self._post_transition_tile_pending = False
        # Visibility mutation already performs canonical z-order updates.
        # Do not issue a deferred completion raise: it can override newer user
        # intent (e.g. another window raised while this transition was active)
        # and reintroduce stale layout until the next explicit relayout.
        return

    def _finalize_show_handoff_position(self) -> None:
        if self._target_progress < 0.5:
            return
        target_rect = getattr(self.window, "_window_tiling_target_rect", None)
        frozen_target = self._frozen_tiling_target_center
        if not isinstance(target_rect, pygame.Rect) and frozen_target is None:
            return
        current = pygame.Rect(getattr(self.window, "rect", pygame.Rect(0, 0, 0, 0)))
        if isinstance(target_rect, pygame.Rect):
            # Always trust the latest solved target; a relayout during the show
            # fade has already moved the visual center with it.
            target_rect = pygame.Rect(target_rect)
        else:
            # No tiled target to hand off to: keep the live position (the fade
            # was centered there). The guard above returns when frozen_target is
            # None, so this branch is only reached with a frozen target set.
            target_rect = pygame.Rect(current)

        move_by = getattr(self.window, "move_by", None)
        if callable(move_by):
            dx = int(target_rect.x - current.x)
            dy = int(target_rect.y - current.y)
            if dx != 0 or dy != 0:
                move_by(dx, dy)

        self.window._window_tiling_target_rect = pygame.Rect(target_rect)

        # The show transition owns the window's scale while it plays. If a size
        # tween was in flight, settle it on the committed target zoom before the
        # tween tag is cancelled; otherwise the window would freeze at an
        # intermediate scale (its painted box then no longer matches the slot).
        target_zoom = getattr(self.window, "_window_zoom_animation_target", None)
        if isinstance(target_zoom, (int, float)):
            self.window.zoom = float(target_zoom)
            invalidate = getattr(self.window, "invalidate", None)
            if callable(invalidate):
                invalidate()

        self.window._window_tiling_animating = False
        self.window._window_zoom_animating = False
        self.window._window_zoom_animation_reference = None
        self.window._window_zoom_animation_target = None
        self.window._window_zoom_warm_at = None
        self.window._window_tiling_animation_deadline = None

        app = self._post_transition_tile_app
        tweens = getattr(app, "tweens", None) if app is not None else None
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(f"window_tiling:{id(self.window)}")

    def update(self, dt_seconds: float) -> None:
        if not self._active:
            return
        self._elapsed_seconds = min(self._duration_seconds, self._elapsed_seconds + max(0.0, float(dt_seconds)))
        if self._elapsed_seconds + 1e-9 < self._duration_seconds:
            return
        self._elapsed_seconds = self._duration_seconds
        self._start_progress = self._target_progress
        self._start_center = self._resolved_target_center()
        self._finalize_show_handoff_position()
        self._active = False
        self._issue_post_transition_tile()
        self._run_completion_hook()

    def _run_completion_hook(self) -> None:
        """Run and clear the one-shot completion callback.

        Anything that must happen *after* the post-transition tile registers here: the
        tile re-solves the layout, so work applied mid-animation (a top snap, for one)
        would be moved straight back.
        """
        callback = self.on_transition_complete
        self.on_transition_complete = None
        if callable(callback):
            callback()

    def _ensure_buffer_capacity(self, size: tuple[int, int]) -> None:
        WindowEffectScratchPad.ensure_capacity(self._BUFFER_SLOT, size, growth_factor=1.5)

    def _ensure_scaled_capacity(self, size: tuple[int, int]) -> None:
        WindowEffectScratchPad.ensure_capacity(self._SCALED_SLOT, size, growth_factor=1.5)

    def _iter_control_subtree(self) -> Iterator[Any]:
        root = self.window
        stack = [root]
        seen = set()
        while stack:
            node = stack.pop()
            marker = id(node)
            if marker in seen:
                continue
            seen.add(marker)
            yield node
            children = getattr(node, "children", None)
            if children:
                stack.extend(children)

    def _draw_window_local_buffer(self, theme: ColorTheme, draw_window_standard: Callable[[pygame.Surface, ColorTheme], None]) -> None:
        render_w, render_h = self._render_size
        self._ensure_buffer_capacity((render_w, render_h))
        assert self.buffer is not None

        self.buffer.fill((0, 0, 0, 0), pygame.Rect(0, 0, render_w, render_h))
        window_rect = pygame.Rect(self.window.rect)
        offset_x = -window_rect.left
        offset_y = -window_rect.top
        shifted: list[tuple[Any, pygame.Rect]] = []
        try:
            for control in self._iter_control_subtree():
                rect = getattr(control, "rect", None)
                if isinstance(rect, pygame.Rect):
                    original = rect.copy()
                    control.rect = rect.move(offset_x, offset_y)
                    shifted.append((control, original))
            draw_window_standard(self.buffer, theme)
        finally:
            for control, original in reversed(shifted):
                control.rect = original

    def painted_rect(self) -> pygame.Rect | None:
        """Rect the transition is currently compositing the window into, or None.

        The window is drawn from a natural-size buffer and scaled by
        ``progress * zoom`` around its animated centre, so anything that draws in
        screen space *on top* of a transitioning window (focus hints, for one) has to
        use this rect rather than the window's settled ``display_rect``.
        """
        if not self._active:
            return None
        progress = self.progress()
        if progress <= 1e-3:
            return None
        render_w, render_h = self._render_size
        if render_w <= 0 or render_h <= 0:
            return None
        render_zoom = float(getattr(self.window, "zoom", 1.0) or 1.0)
        effective_scale = max(1e-3, float(progress) * render_zoom)
        rect = pygame.Rect(
            0,
            0,
            max(1, round(render_w * effective_scale)),
            max(1, round(render_h * effective_scale)),
        )
        center_x, center_y = self._current_center()
        rect.center = (round(center_x), round(center_y))
        return rect

    def render(self, surface: pygame.Surface, theme: ColorTheme, draw_window_standard: Callable[[pygame.Surface, ColorTheme], None]) -> None:
        draw_rect = self.painted_rect()
        if draw_rect is None:
            return

        render_w, render_h = self._render_size
        progress = self.progress()
        self._draw_window_local_buffer(theme, draw_window_standard)
        assert self.buffer is not None

        # The local buffer is laid out at the window's natural rect size. The
        # render zoom is a separate per-window scale, so compose it with the
        # visibility progress; otherwise a fading peer paints at natural size
        # and overlaps the focused window during a quick relayout.
        scaled_w, scaled_h = draw_rect.width, draw_rect.height
        self._ensure_scaled_capacity((scaled_w, scaled_h))
        assert self.scaled_buffer is not None

        target = self.scaled_buffer.subsurface(pygame.Rect(0, 0, scaled_w, scaled_h))
        quality = current_animation_quality()
        transform = (
            pygame.transform.smoothscale if quality.smooth_scale else pygame.transform.scale
        )
        transform(
            self.buffer.subsurface(pygame.Rect(0, 0, render_w, render_h)),
            (scaled_w, scaled_h),
            target,
        )
        target.set_alpha(max(0, min(255, round(255.0 * progress))))
        surface.blit(target, draw_rect.topleft)

    def dispose(self) -> None:
        self._active = False
        self._release_surface_pool()
