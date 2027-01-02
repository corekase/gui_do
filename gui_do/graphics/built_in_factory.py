from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter
from typing import TYPE_CHECKING

import pygame
from pygame import Rect, Surface
from pygame.draw import circle, line, polygon, rect as draw_rect
from pygame.transform import rotate, smoothscale

from ..app.first_frame_profiler import first_frame_profiler
from .built_in_definitions import BUILT_IN_COLOURS, draw_box_bitmap, draw_frame_bitmap
from .virtual_canvas import _flood_fill_arg_order

if TYPE_CHECKING:
    from ..theme.color_theme import Theme


HIDE_ICON_FILL = (255, 255, 255)
HIDE_ICON_BORDER = (0, 0, 0)


@dataclass
class InteractiveVisuals:
    idle: Surface
    hover: Surface
    armed: Surface
    disabled: Surface
    disabled_armed: Surface
    hidden: Surface
    hit_rect: Rect


@dataclass
class WindowChromeVisuals:
    title_bar_inactive: Surface
    title_bar_active: Surface


# Normalized right-arrow polygon points derived from the original high-res shape
# and translated to a tight 0,0-based bounds box (width=300, height=300).
_ARROW_POLYGON_BOUNDS = (300, 300)
_ARROW_POLYGON_POINTS_NORMALIZED = (
    (300, 150),
    (50, 300),
    (50, 190),
    (0, 190),
    (0, 110),
    (50, 110),
    (50, 0),
    (300, 150),
)


class BuiltInGraphicsFactory:
    """Built-in bitmap factory for the control API."""

    def __init__(self, theme: Theme, scale: float = 1.0) -> None:
        self.theme = theme
        # Zoom factor for the whole graphics pipeline: window definitions declare
        # design sizes and every derived pixel size resolves through it.
        self.scale = max(0.05, float(scale))
        # Fonts resolve through the theme facade too. ``self.scale`` is the
        # *effective* scale (display_scale * window ratio), while the font
        # manager already applies the display scale to unresolved sizes — so
        # the facade is asked for the view ratio (effective / display_scale)
        # and the factor is applied exactly once on each channel.
        fonts_for = getattr(theme, "fonts_for", None)
        if callable(fonts_for):
            display_scale = max(0.05, float(getattr(theme, "display_scale", 1.0) or 1.0))
            self.fonts = fonts_for(self.scale / display_scale)
        else:
            self.fonts = theme.fonts
        # Style/size/state backgrounds are label-independent; caching them makes a
        # window with many same-size buttons rasterise each backdrop once instead
        # of flood-filling one per button (a major animation/settle cost).
        self._state_bitmap_cache: dict[tuple, Surface] = {}

    def _cached_state_surface(self, key: tuple, build: Callable[[], Surface]) -> Surface:
        cached = self._state_bitmap_cache.get(key)
        if cached is None:
            cached = build()
            if len(self._state_bitmap_cache) >= 512:
                self._state_bitmap_cache.clear()
            self._state_bitmap_cache[key] = cached
        return cached

    def resolve_size(self, pixels: int) -> int:
        """Scale a design-pixel size by this factory's zoom factor."""
        return max(1, round(float(pixels) * self.scale))

    def font_revision(self) -> int:
        return self.fonts.revision

    def render_text(
        self,
        text: str,
        colour: tuple[int, int, int] | None = None,
        shadow: bool = True,
        role_name: str = "body",
    ) -> Surface:
        text_colour = self.theme.text if colour is None else colour
        if not shadow:
            surface = self.fonts.render_text(text, text_colour, role_name=role_name)
        else:
            surface = self.fonts.render_text_with_shadow(
                text, text_colour, self.theme.shadow, role_name=role_name
            )
        return surface

    def _scale_surface(self, surface: Surface) -> Surface:
        """Apply the factory's zoom to a finished bitmap (text, glyph runs)."""
        if abs(self.scale - 1.0) < 1e-6:
            return surface
        width = max(1, round(surface.get_width() * self.scale))
        height = max(1, round(surface.get_height() * self.scale))
        return smoothscale(surface, (width, height))

    @staticmethod
    def _center(bigger: int, smaller: int) -> int:
        return int((bigger / 2) - (smaller / 2))

    def build_disabled_bitmap(self, idle_bitmap: Surface) -> Surface:
        out = idle_bitmap.copy()
        out.fill((160, 160, 160, 255), special_flags=pygame.BLEND_RGBA_MULT)
        return out

    def build_hidden_bitmap(self, size: tuple[int, int]) -> Surface:
        return Surface(size, pygame.SRCALPHA)

    def resolve_visual_state(
        self,
        visuals: InteractiveVisuals,
        *,
        visible: bool,
        enabled: bool,
        armed: bool,
        hovered: bool,
    ) -> Surface:
        if not visible:
            return visuals.hidden
        if not enabled:
            return visuals.disabled_armed if armed else visuals.disabled
        if armed:
            return visuals.armed
        if hovered:
            return visuals.hover
        return visuals.idle

    def _draw_built_in_button_surface(
        self,
        text: str,
        rect: Rect,
        state: str,
        *,
        font_role: str = "body",
        highlight: bool = False,
    ) -> Surface:
        width, height = rect.size

        def _build_background() -> Surface:
            background = Surface((width, height)).convert()
            draw_box_bitmap(background, state, Rect(0, 0, width, height), BUILT_IN_COLOURS)
            return background

        surface = self._cached_state_surface(
            ("box", int(width), int(height), state), _build_background
        ).copy()
        text_bitmap = self.render_text(
            text,
            colour=self.theme.highlight if highlight else self.theme.text,
            role_name=font_role,
        )
        # Centre in the bitmap, with no fixed nudge: a hard-coded 1 px lift is
        # invisible in a 32 px button and reads as "off-centre" in a scaled-down
        # one (a third of the height at zoom 0.35). The other button styles
        # already centre this way.
        text_rect = text_bitmap.get_rect(center=(width // 2, height // 2))
        surface.blit(text_bitmap, text_rect)
        return surface

    def _draw_angle_state(self, size: tuple[int, int], state: str) -> Surface:
        if state == "hover":
            return self._draw_angle_style_bitmap(
                size,
                BUILT_IN_COLOURS["light"],
                BUILT_IN_COLOURS["light"],
            )
        if state == "armed":
            return self._draw_angle_style_bitmap(
                size,
                BUILT_IN_COLOURS["none"],
                BUILT_IN_COLOURS["dark"],
            )
        return self._draw_angle_style_bitmap(
            size,
            BUILT_IN_COLOURS["light"],
            BUILT_IN_COLOURS["medium"],
        )

    def _draw_angle_style_bitmap(
        self,
        size: tuple[int, int],
        border: tuple[int, int, int],
        background: tuple[int, int, int],
    ) -> Surface:
        width, height = size
        supersampled = Surface((width * 10, height * 10), pygame.SRCALPHA).convert_alpha()
        _, _, sw, sh = supersampled.get_rect()
        bevel = sh // 3
        points = (
            (bevel, 0),
            (sw - bevel, 0),
            (sw - 1, bevel),
            (sw - 1, sh - bevel - 1),
            (sw - bevel, sh - 1),
            (bevel, sh - 1),
            (0, sh - bevel),
            (0, bevel),
            (bevel, 0),
        )
        polygon(supersampled, background, points, 0)
        polygon(supersampled, border, points, max(1, bevel // 4))
        return smoothscale(supersampled, (width, height))

    def _draw_rounded_state(self, surface: Surface, state: str) -> None:
        if state == "hover":
            self._draw_round_style_bitmap(
                surface,
                BUILT_IN_COLOURS["light"],
                BUILT_IN_COLOURS["light"],
            )
            return
        if state == "armed":
            self._draw_round_style_bitmap(
                surface,
                BUILT_IN_COLOURS["none"],
                BUILT_IN_COLOURS["dark"],
            )
            return
        self._draw_round_style_bitmap(
            surface,
            BUILT_IN_COLOURS["light"],
            BUILT_IN_COLOURS["medium"],
        )

    def _draw_round_style_bitmap(
        self,
        surface: Surface,
        border: tuple[int, int, int],
        background: tuple[int, int, int],
    ) -> None:
        _, _, width, height = surface.get_rect()
        radius = max(2, height // 4)
        circle(surface, border, (radius, radius), radius, 1, draw_top_left=True)
        circle(surface, border, (width - radius, radius), radius, 1, draw_top_right=True)
        line(surface, border, (radius, 0), (width - radius, 0), 1)
        circle(surface, border, (radius, height - radius), radius, 1, draw_bottom_left=True)
        circle(
            surface,
            border,
            (width - radius, height - radius),
            radius,
            1,
            draw_bottom_right=True,
        )
        line(surface, border, (radius, height - 1), (width - radius, height - 1), 1)
        line(surface, border, (0, radius), (0, height - radius), 1)
        line(surface, border, (width - 1, radius), (width - 1, height - radius), 1)
        # Fill the rounded interior with pygame's native flood fill. The native
        # argument order varies between pygame builds, so probe it once (shared
        # with VirtualCanvas.flood_fill).
        start = (width // 2, height // 2)
        if _flood_fill_arg_order() == "ce":
            pygame.draw.flood_fill(surface, start, background)
        else:
            pygame.draw.flood_fill(surface, background, start)

    def _draw_round_button_surface(
        self,
        text: str,
        rect: Rect,
        state: str,
        *,
        font_role: str = "body",
        highlight: bool = False,
    ) -> Surface:
        width, height = rect.size

        def _build_background() -> Surface:
            background = Surface((width, height), pygame.SRCALPHA).convert_alpha()
            self._draw_rounded_state(background, state)
            return background

        surface = self._cached_state_surface(
            ("round", int(width), int(height), state), _build_background
        ).copy()
        text_bitmap = self.render_text(
            text,
            colour=self.theme.highlight if highlight else self.theme.text,
            role_name=font_role,
        )
        text_rect = text_bitmap.get_rect(center=(width // 2, height // 2))
        surface.blit(text_bitmap, text_rect)
        return surface

    def _draw_angle_button_surface(
        self,
        text: str,
        rect: Rect,
        state: str,
        *,
        font_role: str = "body",
        highlight: bool = False,
    ) -> Surface:
        width, height = rect.size
        surface = self._cached_state_surface(
            ("angle", int(width), int(height), state),
            lambda: self._draw_angle_state((width, height), state),
        ).copy()
        text_bitmap = self.render_text(
            text,
            colour=self.theme.highlight if highlight else self.theme.text,
            role_name=font_role,
        )
        text_rect = text_bitmap.get_rect(center=(width // 2, height // 2))
        surface.blit(text_bitmap, text_rect)
        return surface

    def _draw_check_bitmap(self, state: int, size: int) -> Surface:
        shrink = max(1, int(size * 0.65))
        offset = self._center(size, shrink)
        box_bitmap = Surface((shrink, shrink)).convert()
        if state == 2:
            draw_box_bitmap(box_bitmap, "armed", Rect(0, 0, shrink, shrink), BUILT_IN_COLOURS)
        elif state == 1:
            draw_box_bitmap(box_bitmap, "hover", Rect(0, 0, shrink, shrink), BUILT_IN_COLOURS)
        else:
            draw_box_bitmap(box_bitmap, "idle", Rect(0, 0, shrink, shrink), BUILT_IN_COLOURS)

        complete = Surface((size, size), pygame.SRCALPHA).convert_alpha()
        complete.blit(box_bitmap, (offset, offset))
        if state in (1, 2):
            glyph = Surface((400, 400), pygame.SRCALPHA).convert_alpha()
            points = (
                (20, 200),
                (80, 140),
                (160, 220),
                (360, 0),
                (400, 60),
                (160, 320),
                (20, 200),
            )
            polygon(glyph, BUILT_IN_COLOURS["full"], points, 0)
            polygon(glyph, BUILT_IN_COLOURS["none"], points, 20)
            complete.blit(smoothscale(glyph, (size, size)), (0, 0))
        return complete

    def draw_checkbox_bitmap(self, state: str, size: int) -> Surface:
        """Return a checkbox bitmap for one of: idle, hover, armed."""
        mapping = {
            "idle": 0,
            "hover": 1,
            "armed": 2,
        }
        index = mapping.get(str(state).strip().lower(), 0)
        return self._draw_check_bitmap(index, int(size))

    def _draw_check_style_surface(
        self,
        text: str,
        rect: Rect,
        state: int,
        *,
        font_role: str = "body",
        highlight: bool = False,
    ) -> Surface:
        text_bitmap = self.render_text(
            text,
            colour=self.theme.highlight if highlight else self.theme.text,
            role_name=font_role,
        )
        _, _, _, text_height = text_bitmap.get_rect()
        y_offset = self._center(rect.height, text_height)
        complete = Surface((rect.width, rect.height), pygame.SRCALPHA).convert_alpha()
        complete.blit(self._draw_check_bitmap(state, text_height), (0, y_offset))
        complete.blit(text_bitmap, (text_height + 2, y_offset))
        return complete

    def _draw_radio_style_surface(
        self,
        text: str,
        rect: Rect,
        col1: tuple[int, int, int],
        col2: tuple[int, int, int],
        *,
        font_role: str = "body",
        highlight: bool = False,
    ) -> Surface:
        text_bitmap = self.render_text(
            text,
            colour=self.theme.highlight if highlight else self.theme.text,
            role_name=font_role,
        )
        _, _, _, text_height = text_bitmap.get_rect()
        y_offset = self._center(rect.height, text_height)
        complete = Surface((rect.width, rect.height), pygame.SRCALPHA).convert_alpha()
        radio_bitmap = self.draw_radio_bitmap(text_height, col1, col2)
        complete.blit(radio_bitmap, (0, y_offset))
        complete.blit(text_bitmap, (text_height + 2, y_offset))
        return complete

    def build_interactive_visuals(
        self,
        style: str,
        text: str,
        rect: Rect,
        *,
        font_role: str = "body",
    ) -> InteractiveVisuals:
        start = perf_counter()
        style_key = (style or "box").lower()
        if style_key == "radio":
            idle = self._draw_radio_style_surface(
                text,
                rect,
                BUILT_IN_COLOURS["light"],
                BUILT_IN_COLOURS["dark"],
                font_role=font_role,
                highlight=False,
            )
            hover = self._draw_radio_style_surface(
                text,
                rect,
                BUILT_IN_COLOURS["full"],
                BUILT_IN_COLOURS["none"],
                font_role=font_role,
                highlight=False,
            )
            armed = self._draw_radio_style_surface(
                text,
                rect,
                BUILT_IN_COLOURS["highlight"],
                BUILT_IN_COLOURS["dark"],
                font_role=font_role,
                highlight=False,
            )
        elif style_key == "round":
            idle = self._draw_round_button_surface(
                text,
                rect,
                "idle",
                font_role=font_role,
                highlight=False,
            )
            hover = self._draw_round_button_surface(
                text,
                rect,
                "hover",
                font_role=font_role,
                highlight=False,
            )
            armed = self._draw_round_button_surface(
                text,
                rect,
                "armed",
                font_role=font_role,
                highlight=True,
            )
        elif style_key == "angle":
            idle = self._draw_angle_button_surface(
                text,
                rect,
                "idle",
                font_role=font_role,
                highlight=False,
            )
            hover = self._draw_angle_button_surface(
                text,
                rect,
                "hover",
                font_role=font_role,
                highlight=False,
            )
            armed = self._draw_angle_button_surface(
                text,
                rect,
                "armed",
                font_role=font_role,
                highlight=True,
            )
        elif style_key == "check":
            idle = self._draw_check_style_surface(
                text,
                rect,
                0,
                font_role=font_role,
                highlight=False,
            )
            hover = self._draw_check_style_surface(
                text,
                rect,
                1,
                font_role=font_role,
                highlight=False,
            )
            armed = self._draw_check_style_surface(
                text,
                rect,
                2,
                font_role=font_role,
                highlight=False,
            )
        else:
            idle = self._draw_built_in_button_surface(
                text,
                rect,
                "idle",
                font_role=font_role,
                highlight=False,
            )
            hover = self._draw_built_in_button_surface(
                text,
                rect,
                "hover",
                font_role=font_role,
                highlight=False,
            )
            armed = self._draw_built_in_button_surface(
                text,
                rect,
                "armed",
                font_role=font_role,
                highlight=True,
            )

        disabled = self.build_disabled_bitmap(idle)
        disabled_armed = self.build_disabled_bitmap(armed)
        hidden = self.build_hidden_bitmap((idle.get_width(), idle.get_height()))
        first_frame_profiler().record_once(
            "visual.interactive",
            f"{style_key}:{font_role}:{rect.width}x{rect.height}:{text}",
            (perf_counter() - start) * 1000.0,
            detail="build_interactive_visuals",
        )
        return InteractiveVisuals(
            idle=idle,
            hover=hover,
            armed=armed,
            disabled=disabled,
            disabled_armed=disabled_armed,
            hidden=hidden,
            hit_rect=Rect(rect),
        )

    def build_frame_visuals(self, rect: Rect) -> InteractiveVisuals:
        start = perf_counter()
        width, height = rect.size
        idle = Surface((width, height)).convert()
        hover = Surface((width, height)).convert()
        armed = Surface((width, height)).convert()
        draw_box_bitmap(idle, "idle", Rect(0, 0, width, height), BUILT_IN_COLOURS)
        draw_box_bitmap(hover, "hover", Rect(0, 0, width, height), BUILT_IN_COLOURS)
        draw_box_bitmap(armed, "armed", Rect(0, 0, width, height), BUILT_IN_COLOURS)
        disabled = self.build_disabled_bitmap(idle)
        disabled_armed = self.build_disabled_bitmap(armed)
        hidden = self.build_hidden_bitmap((width, height))
        first_frame_profiler().record_once(
            "visual.frame",
            f"{width}x{height}",
            (perf_counter() - start) * 1000.0,
            detail="build_frame_visuals",
        )
        return InteractiveVisuals(
            idle=idle,
            hover=hover,
            armed=armed,
            disabled=disabled,
            disabled_armed=disabled_armed,
            hidden=hidden,
            hit_rect=Rect(rect),
        )

    def draw_radio_bitmap(
        self,
        size: int,
        col1: tuple[int, int, int],
        col2: tuple[int, int, int],
    ) -> Surface:
        surface = Surface((size, size), pygame.SRCALPHA).convert_alpha()
        centre = (size // 2, size // 2)
        outer_radius = max(2, size // 2)
        ring_width = max(1, size // 8)
        circle(surface, col1, centre, outer_radius)
        circle(surface, col2, centre, outer_radius, ring_width)
        return surface

    def build_window_chrome_visuals(
        self,
        width: int,
        titlebar_height: int,
        title: str,
        *,
        title_font_role: str = "title",
    ) -> WindowChromeVisuals:
        start = perf_counter()
        title_font = self.fonts.get_font(title_font_role)
        # Design floors resolve through this factory's ratio, or the chrome keeps
        # full-size metrics inside a scaled window.
        font_based_height = max(
            self.resolve_size(14), title_font.get_linesize() + self.resolve_size(8)
        )
        requested_height = max(2, self.resolve_size(titlebar_height))
        # Respect caller-provided titlebar height so text centering aligns with
        # the actual bar size, while still preventing glyph clipping.
        chrome_height = max(requested_height, font_based_height)

        inactive = Surface((width, chrome_height)).convert()
        active = Surface((width, chrome_height)).convert()

        draw_frame_bitmap(
            inactive,
            BUILT_IN_COLOURS["none"],
            BUILT_IN_COLOURS["dark"],
            BUILT_IN_COLOURS["none"],
            BUILT_IN_COLOURS["full"],
            BUILT_IN_COLOURS["dark"],
            Rect(0, 0, width, chrome_height),
        )
        draw_frame_bitmap(
            active,
            BUILT_IN_COLOURS["light"],
            BUILT_IN_COLOURS["dark"],
            BUILT_IN_COLOURS["full"],
            BUILT_IN_COLOURS["none"],
            BUILT_IN_COLOURS["dark"],
            Rect(0, 0, width, chrome_height),
        )

        inactive_text = self.render_text(title, colour=self.theme.text, role_name=title_font_role)
        active_text = self.render_text(
            title,
            colour=self.theme.highlight,
            role_name=title_font_role,
        )

        inactive_y = self._center(chrome_height, inactive_text.get_rect().height)
        active_y = self._center(chrome_height, active_text.get_rect().height)
        inactive.blit(inactive_text, (5, inactive_y))
        active.blit(active_text, (5, active_y))

        first_frame_profiler().record_once(
            "visual.window_chrome",
            f"{title_font_role}:{width}x{chrome_height}:{title}",
            (perf_counter() - start) * 1000.0,
            detail="build_window_chrome_visuals",
        )

        return WindowChromeVisuals(title_bar_inactive=inactive, title_bar_active=active)


    def draw_window_hide_control_bitmap(
        self,
        size: int,
        col1: tuple[int, int, int],
        col2: tuple[int, int, int],
        *,
        box_state: str = "idle",
    ) -> Surface:
        # Opaque base: a transparent icon let the title bar (or a gap) show through
        # as black panels where the icon's own face should be.
        surface = Surface((size, size)).convert()
        surface.fill(BUILT_IN_COLOURS["light"])
        draw_box_bitmap(surface, box_state, Rect(0, 0, size, size), BUILT_IN_COLOURS)
        # Thick white bar with a thin dark outline: the bar must dominate so that
        # downscaling still reads white, while the outline gives it definition.
        pad_x = max(1, round(size * 0.14))
        bar_h = max(3, round(size * 0.38))
        # Lift the bar a few pixels off the bottom edge for visual balance.
        bottom_margin = max(2, round(size * 0.12))
        bar_y = max(0, size - bar_h - bottom_margin)
        bar_w = max(1, size - (2 * pad_x))
        bar_rect = Rect(pad_x, bar_y, bar_w, bar_h)
        draw_rect(surface, col1, bar_rect)
        # Border width scales with the icon so it survives downscaling (a 1 px
        # design outline vanishes when the bitmap is shrunk).
        draw_rect(surface, col2, bar_rect, max(1, int(size // 12)))
        return surface


    def build_window_hide_control_visuals(self, size: int) -> InteractiveVisuals:
        control_size = max(2, int(size))
        idle = self.draw_window_hide_control_bitmap(
            control_size,
            HIDE_ICON_FILL,
            HIDE_ICON_BORDER,
            box_state="idle",
        )
        hover = self.draw_window_hide_control_bitmap(
            control_size,
            HIDE_ICON_FILL,
            HIDE_ICON_BORDER,
            box_state="hover",
        )
        armed = self.draw_window_hide_control_bitmap(
            control_size,
            HIDE_ICON_FILL,
            HIDE_ICON_BORDER,
            box_state="armed",
        )
        disabled = self.build_disabled_bitmap(idle)
        disabled_armed = self.build_disabled_bitmap(armed)
        hidden = self.build_hidden_bitmap((control_size, control_size))
        return InteractiveVisuals(
            idle=idle,
            hover=hover,
            armed=armed,
            disabled=disabled,
            disabled_armed=disabled_armed,
            hidden=hidden,
            hit_rect=Rect(0, 0, control_size, control_size),
        )

    def draw_arrow_visuals(self, rect: Rect, direction: int) -> InteractiveVisuals:
        visuals = self.build_frame_visuals(rect)
        size = min(rect.width, rect.height)
        supersample = max(32, size * 8)
        glyph_supersampled = Surface((supersample, supersample), pygame.SRCALPHA).convert_alpha()
        inset_sup = max(1, round(supersample * 0.10))
        draw_w = max(1, supersample - (2 * inset_sup))
        draw_h = max(1, supersample - (2 * inset_sup))
        src_w, src_h = _ARROW_POLYGON_BOUNDS
        sx = (draw_w - 1) / max(1, src_w)
        sy = (draw_h - 1) / max(1, src_h)
        scaled_points = [
            (round(inset_sup + (px * sx)), round(inset_sup + (py * sy)))
            for px, py in _ARROW_POLYGON_POINTS_NORMALIZED
        ]
        polygon(glyph_supersampled, BUILT_IN_COLOURS["full"], scaled_points, 0)
        outline = max(1, round(supersample * (20.0 / 400.0)))
        polygon(glyph_supersampled, BUILT_IN_COLOURS["none"], scaled_points, outline)
        glyph_rotated = rotate(glyph_supersampled, int(direction) % 360)
        glyph = smoothscale(glyph_rotated, (size, size))
        glyph_x = self._center(rect.width, size)
        glyph_y = self._center(rect.height, size)
        for surf in (visuals.idle, visuals.hover, visuals.armed):
            surf.blit(glyph, (glyph_x, glyph_y))
        # Disabled state should include the arrow glyph as a dimmed variant of idle.
        visuals.disabled = self.build_disabled_bitmap(visuals.idle)
        return visuals
