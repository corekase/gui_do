from typing import TYPE_CHECKING

import pygame

if TYPE_CHECKING:
    from ..theme.color_theme import ColorTheme
    from .gui_application import GuiApplication
    from .scene import Scene


class Renderer:
    """Renderer that draws one scene with one color theme."""

    def __init__(self) -> None:
        # Cache for scaled background bitmap: (source_bitmap_id, target_size) → scaled_surface
        self._bg_cache: tuple | None = None
        # Cache for the scaled software cursor: (source_surface, scale) →
        # (scaled_surface, scaled_hotspot). The display scale is fixed for the
        # session, so the cursor rasterises once per source/scale pair.
        self._cursor_cache: tuple | None = None

    @staticmethod
    def _cursor_scale(app: "GuiApplication | None") -> float:
        """Display scale the software cursor renders at (the output-size factor).

        The hardware cursor is hidden (``pygame.mouse.set_visible(False)``) and
        the cursor surface is blitted here, so it must scale with the display
        like every other graphic — a 12px cursor on a 4K session would otherwise
        render at half its intended size.
        """
        vr = getattr(app, "virtual_resolution", None)
        if vr is None:
            return 1.0
        try:
            return max(0.05, float(vr.scale_factor))
        except AttributeError:
            return 1.0

    def _scaled_cursor(self, cursor_surface: pygame.Surface, hotspot: tuple[int, int], scale: float) -> tuple[pygame.Surface, tuple[int, int]]:
        """Return (surface, hotspot) scaled by *scale*, cached per source/scale."""
        cache = self._cursor_cache
        if cache is not None:
            cached_src, cached_scale, scaled, scaled_hot = cache
            if cached_src is cursor_surface and abs(cached_scale - scale) <= 1e-6:
                return scaled, scaled_hot
        if abs(scale - 1.0) < 1e-6:
            scaled = cursor_surface
            scaled_hot = hotspot
        else:
            width = max(1, round(cursor_surface.get_width() * scale))
            height = max(1, round(cursor_surface.get_height() * scale))
            scaled = pygame.transform.smoothscale(cursor_surface, (width, height))
            # The hotspot marks the cursor tip; scale it so the tip still lands
            # on the pointer after the surface grows.
            scaled_hot = (round(hotspot[0] * scale), round(hotspot[1] * scale))
        self._cursor_cache = (cursor_surface, scale, scaled, scaled_hot)
        return scaled, scaled_hot

    def render(self, surface: pygame.Surface, scene: "Scene", theme: "ColorTheme", app: "GuiApplication | None" = None) -> list[pygame.Rect] | None:
        is_full_redraw = True
        dirty_rects = []
        if app is not None:
            is_full_redraw, dirty_rects = app.invalidation.begin_frame()
        restored = False
        if app is not None:
            restored = bool(app.restore_pristine(surface=surface))
        if not restored:
            surface.fill(theme.background)
            if theme.background_bitmap is not None:
                target_size = surface.get_size()
                bitmap = theme.background_bitmap
                cache = self._bg_cache
                if cache is None:
                    cached_bitmap = None
                    cached_size = None
                else:
                    cached_bitmap, cached_size, cached_scaled = cache
                if cached_bitmap is not bitmap or cached_size != target_size:
                    cached_scaled = pygame.transform.smoothscale(bitmap, target_size)
                    self._bg_cache = (bitmap, target_size, cached_scaled)
                surface.blit(cached_scaled, (0, 0))
        if app is not None:
            app.draw_screen_features(surface, theme)
        scene.draw(surface, theme, app=app)
        if app is not None:
            app.overlay.draw(surface, theme)
            app.toasts.draw(surface, theme)
            app.drag_drop.draw(surface, theme)
        if app is None:
            return None
        cursor_asset = app.get_active_cursor()
        if cursor_asset is None:
            app.invalidation.end_frame()
            return None if is_full_redraw else dirty_rects
        cursor_surface, hotspot = cursor_asset
        scale = self._cursor_scale(app)
        cursor_surface, hotspot = self._scaled_cursor(cursor_surface, hotspot, scale)
        # Lock invariant (GuiApplication.set_lock_point): locked implies a lock
        # point; fall back to the logical pointer if it is ever cleared early.
        if app.mouse_point_locked and app.lock_point_pos is not None:
            anchor = app.lock_point_pos
        else:
            anchor = app.logical_pointer_pos
        ax, ay = anchor
        hx, hy = hotspot
        surface.blit(cursor_surface, (ax - hx, ay - hy))
        app.invalidation.end_frame()
        return None if is_full_redraw else dirty_rects
