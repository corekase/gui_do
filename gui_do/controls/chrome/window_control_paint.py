"""Window control paint mixin: chrome layout, the standard draw pass, the
render-zoom canvas pipeline and the painted-geometry properties.
"""
from __future__ import annotations

from time import perf_counter
from typing import TYPE_CHECKING, cast

import pygame
from pygame import Rect
from pygame.draw import rect as draw_rect

from ...app.first_frame_profiler import first_frame_profiler
from ...graphics.frame_quality import animation_frame_serial, current_animation_quality

if TYPE_CHECKING:
    from ..base.ui_node import UiNode
    from ..input.image_button_control import ImageButtonControl
    from ...app.virtual_resolution import VirtualResolution
    from ...graphics.built_in_factory import (
        BuiltInGraphicsFactory,
        InteractiveVisuals,
        WindowChromeVisuals,
    )
    from ...graphics.shear_window import ShearWindowController
    from ...graphics.window_visibility_transition import WindowVisibilityTransitionController
    from ...theme.color_theme import Theme


class _WindowControlPaintMixin:
    """Chrome layout, standard draw and the render-zoom pipeline
    (mixin for WindowControl)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # WindowControl owns the runtime attributes.
        rect: Rect
        children: list[UiNode]
        visible: bool
        enabled: bool
        control_id: str
        zoom: float
        title: str
        titlebar_height: int
        active: bool
        title_font_role: str
        virtual_resolution: VirtualResolution | None
        _content_size: tuple[int, int]
        _TITLEBAR_MIN_HEIGHT: int
        _render_zoom_active: bool
        _render_zoom_value: float | None
        _zoom_canvas: pygame.Surface | None
        _zoom_canvas_size: tuple[int, int]
        _zoom_canvas_token: object | None
        _zoom_needs_repaint: bool
        _window_zoom_animating: bool
        _window_zoom_animation_reference: float | None
        _window_zoom_animation_target: float | None
        _window_zoom_warm_at: float | None
        _animated_zoom_scaled: pygame.Surface | None
        _animated_zoom_scaled_size: tuple[int, int]
        _disabled_overlay: pygame.Surface | None
        _disabled_overlay_size: tuple[int, int]
        _frame_visuals: InteractiveVisuals | None
        _frame_visual_size: tuple[int, int] | tuple[int, int, float]
        _chrome: WindowChromeVisuals | None
        _chrome_size: object
        _hide_control_button: ImageButtonControl
        _hide_control_visual_size: tuple[int, int] | tuple[int, str]
        visibility_transition_controller: WindowVisibilityTransitionController | None
        shear_active: bool
        shear_controller: ShearWindowController | None

        def restore_pristine(self, surface: pygame.Surface) -> bool: ...

        def invalidate(self) -> None: ...

        def _mark_content_host_rect_dirty(self) -> None: ...

        def _sync_content_host_rect(self) -> None: ...

        def _notify_presenter_resized(self) -> None: ...

        def title_bar_rect(self) -> Rect: ...

        def content_rect(self) -> Rect: ...

        def _include_window_hide_image_button(self) -> bool: ...

        def _ensure_hide_control_button_visuals(self, theme: Theme) -> None: ...

        def _sync_hide_control_button_rect(self) -> None: ...

    def _active_render_zoom(self) -> float:
        """The zoom the current draw pass renders at.

        During a buffered animation frame the subtree is rendered at the canvas
        ``render_zoom`` and then scaled to the live display rect. Chrome bitmaps
        must be designed against that same ratio: using the live tween zoom made
        the titlebar and hide icon grow at a different rate than the window.
        """
        if bool(getattr(self, "_render_zoom_active", False)):
            value = getattr(self, "_render_zoom_value", None)
            if isinstance(value, (int, float)) and float(value) > 0.0:
                return float(value)
        return float(getattr(self, "zoom", 1.0) or 1.0)

    def _feature_zoom(self, theme: Theme) -> float:
        """This window's feature-reference ratio relative to the session display scale.

        The window's geometry resolves through its own virtual-resolution
        profile (the feature's reference calibration); fonts and paint resolve
        through the session-level theme factory. This ratio is the factor that
        brings the font/paint channel into agreement with the geometry channel
        so controls scale uniformly. Returns 1.0 when the window carries no
        profile (session calibration) or the two scales already agree.
        """
        profile = self.virtual_resolution
        if profile is None:
            return 1.0
        display_scale = max(0.05, float(getattr(theme, "display_scale", 1.0) or 1.0))
        return float(profile.scale_factor) / display_scale

    def _scaled_titlebar_min_height(self, zoom: float | None = None) -> int:
        """Design minimum titlebar height at a given render zoom.

        ``zoom`` defaults to the window's live render zoom. Pass the canvas
        ``render_zoom`` when rendering a buffered animation frame: using the
        live (animating) zoom there made the titlebar and its text grow at a
        different rate than the scaled subtree.
        """
        render_zoom = float(getattr(self, "zoom", 1.0) or 1.0) if zoom is None else float(zoom)
        return max(1, round(self._TITLEBAR_MIN_HEIGHT * render_zoom))

    def _draw_default_window_background(
        self,
        surface: pygame.Surface,
        theme: Theme,
        factory: BuiltInGraphicsFactory,
        *,
        visible_for_visuals: bool,
    ) -> None:
        visual_size = (
            self.rect.width,
            self.rect.height,
            round(float(getattr(factory, "scale", 1.0)), 4),
        )
        if self._frame_visuals is None or self._frame_visual_size != visual_size:
            self._frame_visuals = factory.build_frame_visuals(self.rect)
            self._frame_visual_size = visual_size
        selected = factory.resolve_visual_state(
            self._frame_visuals,
            visible=bool(visible_for_visuals),
            enabled=self.enabled,
            armed=False,
            hovered=False,
        )
        surface.blit(selected, self.rect)

    @property
    def display_rect(self) -> Rect:
        """Screen rect the window occupies after render zoom (one transform)."""
        zoom = float(getattr(self, "zoom", 1.0) or 1.0)
        if abs(zoom - 1.0) < 1e-6:
            return Rect(self.rect)
        return Rect(
            int(self.rect.x),
            int(self.rect.y),
            max(1, round(int(self.rect.width) * zoom)),
            max(1, round(int(self.rect.height) * zoom)),
        )

    @property
    def painted_rect(self) -> Rect:
        """Screen rect the window is *actually* painted into this frame.

        A visibility transition composites the window from a natural-size buffer
        scaled by its progress, so during an open/close animation this is smaller than
        ``display_rect``. Anything drawn in screen space over the window (focus hints)
        must use this rect or it stays at the settled size while the window grows.
        """
        controller = self.visibility_transition_controller
        if controller is not None:
            rect = controller.painted_rect()
            if rect is not None:
                return Rect(rect)
        return self.display_rect

    @property
    def painted_scale(self) -> float:
        """Scale applied to this window's content in the current frame."""
        base = self.rect
        fallback = float(getattr(self, "zoom", 1.0) or 1.0)
        if base.width <= 0:
            return fallback
        return float(self.painted_rect.width) / float(base.width)

    def _draw_standard(
        self,
        surface: pygame.Surface,
        theme: Theme,
        *,
        force_visible_visuals: bool = False,
    ) -> None:
        self._sync_content_host_rect()
        visible_for_visuals = bool(self.visible or force_visible_visuals)
        factory = theme.graphics_factory
        if not self.restore_pristine(surface):
            self._draw_default_window_background(
                surface,
                theme,
                factory,
                visible_for_visuals=visible_for_visuals,
            )
        self.ensure_chrome_layout(theme, record_profile=True)
        chrome = cast("WindowChromeVisuals", self._chrome)
        title_bitmap = chrome.title_bar_active if self.active else chrome.title_bar_inactive
        # Blit the bar at the bitmap's own size: the bitmap centres the title for
        # *its* height, so using a different rect height pushed the text down.
        bar_rect = self.title_bar_rect()
        target = (max(1, int(bar_rect.width)), max(1, int(bar_rect.height)))
        if title_bitmap.get_size() != target:
            key = (id(title_bitmap), target)
            if getattr(self, "_bar_scaled_key", None) != key:
                from pygame.transform import smoothscale

                self._bar_scaled = smoothscale(title_bitmap, target)
                self._bar_scaled_key = key
            surface.blit(self._bar_scaled, bar_rect.topleft)
        else:
            surface.blit(title_bitmap, bar_rect.topleft)
        border_width = max(1, round(2 * self._active_render_zoom()))
        draw_rect(surface, theme.dark, self.rect, border_width)
        include_hide = self._include_window_hide_image_button()
        if include_hide:
            self._ensure_hide_control_button_visuals(theme)
            self._sync_hide_control_button_rect()
        self._hide_control_button.enabled = self.enabled
        self._hide_control_button.visible = visible_for_visuals and include_hide
        if include_hide:
            self._hide_control_button.draw(surface, theme)

        # Debug overlay removed; normal rendering restored.

        if not self.enabled:
            overlay_size = (self.rect.width, self.rect.height)
            if self._disabled_overlay is None or self._disabled_overlay_size != overlay_size:
                wash = pygame.Surface((self.rect.width, self.rect.height), pygame.SRCALPHA)
                wash.fill((50, 50, 50, 120))
                self._disabled_overlay = wash
                self._disabled_overlay_size = overlay_size
            surface.blit(self._disabled_overlay, self.rect.topleft)
        previous_clip = surface.get_clip()
        content_clip = self.content_rect()
        clip_rect = previous_clip.clip(content_clip)
        surface.set_clip(clip_rect)
        try:
            # The window's geometry resolves through its feature-reference
            # profile while fonts/paint resolve through the session-level theme.
            # Compose the feature zoom into the theme handed to content children
            # so their text and bitmaps scale with their rects. During animation
            # ``theme`` is already ``theme.scaled(render_zoom)``; the composed
            # ``scaled()`` layers the feature ratio on top without losing it.
            feature_zoom = self._feature_zoom(theme)
            content_theme = (
                theme.scaled(feature_zoom)
                if abs(feature_zoom - 1.0) > 1e-6 and hasattr(theme, "scaled")
                else theme
            )
            for child in self.children:
                if child.visible:
                    child.draw(surface, content_theme)
        finally:
            surface.set_clip(previous_clip)

    def ensure_chrome_layout(self, theme: Theme, *, record_profile: bool = False) -> None:
        """Build the title bar at design size and let the blit scale it.

        Chrome rasterised at postage-stamp sizes loses its bands and colours; the
        bitmap is therefore always generated at natural size from the unscaled
        factory and scaled into the drawn bar with ``smoothscale``.
        """
        zoom = self._active_render_zoom()
        factory_for = getattr(theme, "factory_for", None)
        factory = factory_for(1.0) if callable(factory_for) else theme.graphics_factory
        font_revision = factory.font_revision()
        design_width = max(1, round(int(self.rect.width) / zoom))
        # ``titlebar_height`` is a physical pixel count, but the factory
        # resolves sizes through its scale (the display scale for the
        # assigned factory). Feed *design* pixels in, or the resolved bar
        # height written back below doubles on every rebuild at display
        # scales above 1 — an unbounded titlebar growth loop that grows
        # the window taller every frame.
        factory_scale = max(0.05, float(getattr(factory, "scale", 1.0)))
        design_bar = max(1, round(int(self.titlebar_height) / (zoom * factory_scale)))
        chrome_key = (design_width, design_bar, self.title, self.title_font_role, font_revision)
        if self._chrome is not None and self._chrome_size == chrome_key:
            return

        start = perf_counter()
        chrome_visuals = factory.build_window_chrome_visuals(
            design_width,
            design_bar,
            self.title,
            title_font_role=self.title_font_role,
        )
        self._chrome = chrome_visuals
        old_titlebar_height = self.titlebar_height
        old_total_height = int(self.rect.height)
        chrome_height = chrome_visuals.title_bar_active.get_height()
        self.titlebar_height = max(
            self._scaled_titlebar_min_height(), max(1, round(chrome_height * zoom))
        )
        self.rect.height = int(self._content_size[1] + self.titlebar_height)
        if self.titlebar_height != old_titlebar_height:
            self._mark_content_host_rect_dirty()
            self._sync_content_host_rect()
        if self.titlebar_height != old_titlebar_height or int(self.rect.height) != old_total_height:
            self._notify_presenter_resized()
        self._chrome_size = chrome_key
        if record_profile:
            first_frame_profiler().record_once(
                "control.first_draw",
                f"window:{self.control_id}",
                (perf_counter() - start) * 1000.0,
                detail=f"title={self.title}",
            )

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        # Workspace suppression: a window outside the current workspace must not be
        # drawn by ANY path (visibility transitions and prewarm bypass the scene's
        # own filtering and painted it at its stale, overlapping position).
        if bool(getattr(self, "_workspace_hidden", False)):
            return
        # A visibility transition owns the draw: render it directly in screen space.
        # Routing through the zoom canvas would composite the transition's
        # screen-space ``painted_rect`` into the local-space canvas, clipping the
        # grow/fade. The transition's ``render`` already accounts for the live zoom
        # via ``painted_rect`` (``progress * zoom`` scaling around the slot centre),
        # so the zoom tween's visual effect is preserved without the zoom canvas.
        controller = self.visibility_transition_controller
        if controller is not None and controller.should_render():
            self._draw_at_native(surface, theme)
            return
        zoom = float(getattr(self, "zoom", 1.0) or 1.0)
        # A zoom tween must stay on the animation path even as it approaches 1.0,
        # otherwise it snaps to a full native rebuild for the last frames.
        animating = bool(getattr(self, "_window_zoom_animating", False))
        if abs(zoom - 1.0) < 1e-6 and not animating:
            self._draw_at_native(surface, theme)
            return
        self._draw_zoomed(surface, theme, zoom)

    def _draw_zoomed(self, surface: pygame.Surface, theme: Theme, zoom: float) -> None:
        """Draw the window with its whole subtree laid out at ``zoom``.

        Every rect in the subtree is re-placed relative to the window origin and
        scaled by ``zoom``, then drawn into a display-sized canvas with a theme
        whose graphics factory resolves sizes at the same ratio. Text, frames and
        bitmaps are therefore rasterised at their final size (no down-blit), and
        the original geometry is restored afterwards.

        While a size tween is in flight the subtree is instead drawn once at
        natural size and the finished buffer is scaled to the animation frame:
        scaling geometry every frame forces every control to rebuild its
        bitmaps (rounded buttons flood-fill their background) at a new pixel
        size, which is far more expensive than one smoothscale. The crisp native
        pass returns as soon as the tween settles.
        """
        if self._should_use_buffered_zoom():
            self._draw_zoomed_buffered(surface, theme, zoom)
            return
        display = self.display_rect
        canvas = self._render_zoomed_canvas(theme, zoom)
        surface.blit(canvas, display.topleft)
        # Keep the window dirty while zoomed. Child invalidate() calls can early-out on
        # a stale ``_dirty`` flag (verified: the window stayed clean when a slider
        # invalidated), so relying on the subtree to mark the window leaves moving
        # children unrepainted. The ``invalidate`` override maps this to the display
        # rect, so the cost is this window only.
        self.invalidate()
        self._zoom_needs_repaint = False

    def _render_zoomed_canvas(
        self, theme: Theme, render_zoom: float
    ) -> pygame.Surface:
        """Render the subtree at ``render_zoom`` into the reusable zoom canvas."""
        size = (
            max(1, round(int(self.rect.width) * render_zoom)),
            max(1, round(int(self.rect.height) * render_zoom)),
        )
        if self._zoom_canvas is None or self._zoom_canvas_size != size:
            self._zoom_canvas = pygame.Surface(size, pygame.SRCALPHA)
            self._zoom_canvas_size = size
        canvas = self._zoom_canvas
        canvas.fill((0, 0, 0, 0))
        origin_x, origin_y = int(self.rect.x), int(self.rect.y)
        entries = self._subtree_rects()
        old_titlebar_height = int(self.titlebar_height)
        previous_render_zoom = getattr(self, "_render_zoom_value", None)
        self._render_zoom_active = True
        self._render_zoom_value = float(render_zoom)
        try:
            self._scale_rects(entries, render_zoom, origin_x, origin_y)
            # The titlebar is chrome measured in design pixels: scale its real
            # current height with the subtree. Using the *minimum* design height
            # (or the live tween zoom) made the bar shorter than the window's
            # actual bar during buffered animation, then jump at settle.
            self.titlebar_height = max(
                1, round(old_titlebar_height * render_zoom)
            )
            scaled_theme = theme.scaled(render_zoom) if hasattr(theme, "scaled") else theme
            self._draw_at_native(canvas, scaled_theme)
        finally:
            self._restore_rects(entries)
            self.titlebar_height = old_titlebar_height
            self._render_zoom_active = False
            self._render_zoom_value = previous_render_zoom
            # The titlebar buttons are positioned by ``hide_control_rect`` in WINDOW
            # space; the scaled pass leaves them in canvas coordinates, so a click
            # in window space never hit them (hide worked only unscaled).
            self._sync_hide_control_button_rect()
        return canvas

    def _should_use_buffered_zoom(self) -> bool:
        """True while a size tween runs and no visibility/shear effect owns the draw."""
        if not bool(getattr(self, "_window_zoom_animating", False)):
            return False
        if self._render_zoom_active:
            return False
        controller = self.visibility_transition_controller
        return not (controller is not None and controller.should_render())

    def _draw_zoomed_buffered(
        self, surface: pygame.Surface, theme: Theme, zoom: float
    ) -> None:
        """Render at the tween's starting scale, then scale to the live frame.

        Controls keep the bitmaps they built at rest, so an animation frame costs
        one window draw plus one ``smoothscale`` instead of re-rasterising every
        control at a new pixel size. Rendering (rather than snapshotting once)
        keeps live content updating during the tween.
        """
        reference = getattr(self, "_window_zoom_animation_reference", None)
        if not isinstance(reference, (int, float)) or float(reference) <= 0.0:
            reference = float(zoom)
            self._window_zoom_animation_reference = reference
        target = getattr(self, "_window_zoom_animation_target", None)
        warm_at = getattr(self, "_window_zoom_warm_at", None)
        if (
            isinstance(target, (int, float))
            and isinstance(warm_at, (int, float))
            and abs(float(target) - float(reference)) > 1e-6
        ):
            progress = (float(zoom) - float(reference)) / (float(target) - float(reference))
            if progress >= float(warm_at):
                # Move the reference onto the final scale so this window's
                # controls rebuild once, spread across the tween, and the native
                # frame at settle time hits warm caches.
                reference = float(target)
                self._window_zoom_animation_reference = reference
        quality = current_animation_quality()
        render_zoom = float(reference) * quality.buffer_scale
        render_size = (
            max(1, round(int(self.rect.width) * render_zoom)),
            max(1, round(int(self.rect.height) * render_zoom)),
        )
        at_target = (
            isinstance(target, (int, float))
            and abs(float(reference) - float(target)) <= 1e-6
        )
        hold_target = bool(at_target and quality.freeze_target_phase)
        bucket = animation_frame_serial() // max(1, quality.buffer_redraw_divisor)
        cache_token = (
            (round(render_zoom, 4), "settle")
            if hold_target
            else (round(render_zoom, 4), bucket)
        )
        canvas = self._zoom_canvas
        cache_valid = (
            self._zoom_canvas_token == cache_token
            and canvas is not None
            and canvas.get_size() == render_size
        )
        if (
            canvas is None
            or (not hold_target and quality.buffer_redraw_divisor <= 1)
            or not cache_valid
        ):
            canvas = self._render_zoomed_canvas(theme, render_zoom)
            self._zoom_canvas_token = cache_token

        display = self.display_rect
        target_size = (max(1, int(display.width)), max(1, int(display.height)))
        source_size = canvas.get_size()
        if target_size == source_size:
            surface.blit(canvas, display.topleft)
        else:
            scaled = self._animated_zoom_scaled
            width, height = target_size
            if scaled is None or width > scaled.get_width() or height > scaled.get_height():
                capacity = (
                    max(width, int((scaled.get_width() if scaled is not None else width) * 1.5)),
                    max(height, int((scaled.get_height() if scaled is not None else height) * 1.5)),
                )
                scaled = pygame.Surface(capacity, pygame.SRCALPHA)
                self._animated_zoom_scaled = scaled
                self._animated_zoom_scaled_size = capacity
            target = scaled.subsurface(pygame.Rect(0, 0, width, height))
            transform = (
                pygame.transform.smoothscale
                if quality.smooth_scale
                else pygame.transform.scale
            )
            transform(canvas, target_size, target)
            surface.blit(target, display.topleft)
        self.invalidate()
        self._zoom_needs_repaint = False

    def _subtree_rects(self) -> list[tuple[UiNode, Rect]]:
        """Snapshot every rect in this window's subtree (for scaling/restore)."""
        entries: list[tuple[UiNode, Rect]] = [(cast("UiNode", self), Rect(self.rect))]
        stack = list(self.children)
        while stack:
            node = stack.pop()
            rect = getattr(node, "rect", None)
            if isinstance(rect, Rect):
                entries.append((node, Rect(rect)))
            stack.extend(getattr(node, "children", ()))
        return entries

    @staticmethod
    def _scale_rects(
        entries: list[tuple[UiNode, Rect]], zoom: float, origin_x: int, origin_y: int
    ) -> None:
        """Re-place each rect relative to the window origin, scaled by ``zoom``."""
        for node, rect in entries:
            scaled = node.rect
            scaled.x = round((rect.x - origin_x) * zoom)
            scaled.y = round((rect.y - origin_y) * zoom)
            scaled.width = max(1, round(rect.width * zoom))
            scaled.height = max(1, round(rect.height * zoom))

    @staticmethod
    def _restore_rects(entries: list[tuple[UiNode, Rect]], ) -> None:
        for node, rect in entries:
            node.rect = Rect(rect)

    def _draw_at_native(self, surface: pygame.Surface, theme: Theme) -> None:
        transition_controller = self.visibility_transition_controller
        if transition_controller is not None and transition_controller.should_render():
            transition_controller.render(
                surface,
                theme,
                lambda s, t: self._draw_standard(s, t, force_visible_visuals=True),
            )
            return
        # If shear effect is active, render from a fresh per-frame snapshot.
        if self.shear_active and self.shear_controller:
            self.shear_controller.render(surface, theme, self._draw_standard)
            self.shear_active = self.shear_controller.is_active()
            return
        self._draw_standard(surface, theme)
