"""ColorPickerControl — interactive HSV color picker with hex input."""
from __future__ import annotations

import colorsys
from typing import TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ..base.ui_node import UiNode
from ...theme.design_metrics import resolve_design_size

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import Theme

# Layout constants
_HUE_W = 16         # width of the hue strip
_PREVIEW_H = 20     # height of the color preview bar at the bottom
_HEX_H = 24         # height of the hex input row
_PAD = 4            # inner padding
_HEX_W = 80         # width of the hex text field


class ColorPickerControl(UiNode):
    """Interactive HSV color picker control.

    Renders an SV (saturation × value) gradient square on the left, a vertical
    hue strip on the right, a color preview bar, and a hex text input.  All
    components are drawn inline — no overlays required.

    Usage::

        picker = ColorPickerControl(
            "pick", Rect(10, 10, 220, 200),
            color=(255, 128, 0),
            on_change=lambda rgb: print(rgb),
        )
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        color: tuple[int, int, int] = (255, 0, 0),
        *,
        on_change: Callable[[tuple[int, int, int]], None] | None = None,
    ) -> None:
        super().__init__(control_id, rect)
        self.on_change = on_change
        self.tab_index = 0

        # Internal HSV state
        r, g, b = (max(0, min(255, int(c))) for c in color)
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        self._hue: float = h
        self._sat: float = s
        self._val: float = v

        # Drag state
        self._dragging_sv: bool = False
        self._dragging_hue: bool = False

        # Hex edit state
        self._hex_editing: bool = False
        self._hex_text: str = self._rgb_to_hex(r, g, b)
        self._hex_error: bool = False

        # Gradient cache — invalidated when hue changes
        self._sv_surface: pygame.Surface | None = None
        self._sv_surface_hue: float = -1.0
        self._sv_surface_size: tuple[int, int] | None = None
        self._sv_value_mask: pygame.Surface | None = None
        self._sv_value_mask_size: tuple[int, int] | None = None
        self._hue_surface: pygame.Surface | None = None
        self._hue_surface_size: tuple[int, int] | None = None
        self._draw_font_role: str = "color_picker.hex"

    _FONT_SCALE: float = 1.0   # 16/16 — body-size hex entry

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def color(self) -> tuple[int, int, int]:
        """Current color as an ``(r, g, b)`` tuple with values in 0–255."""
        return self._hsv_to_rgb()

    @color.setter
    def color(self, rgb: tuple[int, int, int]) -> None:
        r, g, b = (max(0, min(255, int(c))) for c in rgb)
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        self._hue = h
        self._sat = s
        self._val = v
        self._hex_text = self._rgb_to_hex(r, g, b)
        self._hex_error = False
        self.invalidate()

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def accepts_focus(self) -> bool:
        return self.visible and self.enabled

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: Theme | None = None) -> bool:
        if not self.visible or not self.enabled:
            return False

        sv_rect, hue_rect, _preview_rect, hex_rect = self._layout_rects(theme)

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1:
            pos = event.pos
            if pos is None:
                return False
            if not self.rect.collidepoint(pos):
                if self._hex_editing:
                    self._commit_hex()
                return False
            if sv_rect.collidepoint(pos):
                self._dragging_sv = True
                self._update_sv_from_pos(pos, sv_rect)
                return True
            if hue_rect.collidepoint(pos):
                self._dragging_hue = True
                self._update_hue_from_pos(pos, hue_rect)
                return True
            if hex_rect.collidepoint(pos):
                self._hex_editing = True
                self.invalidate()
                return True
            return True

        if event.kind == EventType.MOUSE_MOTION:
            pos = event.pos
            if pos is None:
                return False
            if self._dragging_sv:
                self._update_sv_from_pos(pos, sv_rect)
                return True
            if self._dragging_hue:
                self._update_hue_from_pos(pos, hue_rect)
                return True

        if event.kind == EventType.MOUSE_BUTTON_UP and event.button == 1:
            self._dragging_sv = False
            self._dragging_hue = False

        if event.kind == EventType.KEY_DOWN and self._focused and event.key is not None:
            return self._handle_key(event.key)

        if event.kind == EventType.TEXT_INPUT and self._focused and self._hex_editing:
            char = event.text or ""
            allowed = set("0123456789abcdefABCDEF#")
            for ch in char:
                if ch in allowed and len(self._hex_text) < 7:
                    self._hex_text += ch
            self._hex_error = False
            self.invalidate()
            return True

        return False

    def reconcile_press(self, wants_press: bool, app: GuiApplication | None = None) -> None:
        if not wants_press and (self._dragging_sv or self._dragging_hue):
            self._dragging_sv = False
            self._dragging_hue = False
            self.invalidate()

    def _handle_key(self, key: int) -> bool:
        if self._hex_editing:
            if key == pygame.K_RETURN or key == pygame.K_KP_ENTER:
                self._commit_hex()
                return True
            if key == pygame.K_ESCAPE:
                self._hex_editing = False
                self._hex_text = self._rgb_to_hex(*self._hsv_to_rgb())
                self._hex_error = False
                self.invalidate()
                return True
            if key == pygame.K_BACKSPACE:
                self._hex_text = self._hex_text[:-1]
                self._hex_error = False
                self.invalidate()
                return True
        return False

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        if not self.visible:
            return

        sv_rect, hue_rect, preview_rect, hex_rect = self._layout_rects(theme)

        # Design-pixel chrome resolves with the theme (PD-21): cursor radii,
        # stroke weights, borders, the hex inset and the corner radii. The
        # themeless layout keeps the raw design contract for probes.
        cursor_r = resolve_design_size(theme, 5)
        cursor_outer = resolve_design_size(theme, 6)
        hairline = resolve_design_size(theme, 1)
        corner = resolve_design_size(theme, 2)

        # SV gradient square
        self._draw_sv_gradient(surface, sv_rect)
        # Draw SV cursor
        cx = sv_rect.x + int(self._sat * (sv_rect.width - 1))
        cy = sv_rect.y + int((1.0 - self._val) * (sv_rect.height - 1))
        pygame.draw.circle(surface, (255, 255, 255), (cx, cy), cursor_r, width=resolve_design_size(theme, 2))
        pygame.draw.circle(surface, (0, 0, 0), (cx, cy), cursor_outer, width=hairline)

        # Hue strip
        self._draw_hue_strip(surface, hue_rect)
        # Hue cursor line
        hy = hue_rect.y + int(self._hue * (hue_rect.height - 1))
        pygame.draw.line(surface, (255, 255, 255), (hue_rect.x, hy), (hue_rect.right - 1, hy), resolve_design_size(theme, 2))

        # Color preview
        pygame.draw.rect(surface, self._hsv_to_rgb(), preview_rect)
        border = getattr(theme, "border", (80, 80, 80))
        pygame.draw.rect(surface, border, preview_rect, width=hairline)

        # Hex input
        hex_bg = getattr(theme, "input_bg", (40, 40, 40))
        if self._hex_editing:
            hex_bg = getattr(theme, "input_focused", (45, 45, 60))
        pygame.draw.rect(surface, hex_bg, hex_rect, border_radius=corner)
        hex_border = (200, 50, 50) if self._hex_error else border
        pygame.draw.rect(surface, hex_border, hex_rect, width=hairline, border_radius=corner)
        if theme is None or not hasattr(theme, "fonts") or theme.fonts is None:
            raise RuntimeError("ColorPickerControl requires a non-None theme with a valid 'fonts' attribute. Ensure theme is passed everywhere this control is used.")
        font = theme.fonts.font_instance(self._draw_font_role, size=theme.fonts.scaled_size(self._FONT_SCALE))
        text_color = theme.text
        display_hex = self._hex_text + ("|" if self._hex_editing else "")
        hex_surf = font.render(display_hex, True, text_color)
        surface.blit(hex_surf, (hex_rect.x + resolve_design_size(theme, 3), hex_rect.centery - hex_surf.get_height() // 2))

        # Focus ring
        if self._focused:
            focus_color = getattr(theme, "focus_ring", (0, 150, 255))
            pygame.draw.rect(surface, focus_color, self.rect, width=hairline, border_radius=corner)

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _layout_rects(self, theme: Theme | None = None) -> tuple[Rect, Rect, Rect, Rect]:
        """Component rects in the caller's space (design with no theme).

        The layout constants are design pixels (PD-21): the draw and the hit
        path resolve them through the theme's factory, or the bottom strip
        stays design-sized inside a resolved (physical) rect and the hex field
        overflows the slot once the display scale departs from 1.0.
        """
        r = self.rect
        if theme is None:
            hue_w, preview_h, hex_h, pad, hex_w = _HUE_W, _PREVIEW_H, _HEX_H, _PAD, _HEX_W
        else:
            hue_w = resolve_design_size(theme, _HUE_W)
            preview_h = resolve_design_size(theme, _PREVIEW_H)
            hex_h = resolve_design_size(theme, _HEX_H)
            pad = resolve_design_size(theme, _PAD)
            hex_w = resolve_design_size(theme, _HEX_W)
        bottom_strip_h = preview_h + pad + hex_h
        sv_h = max(1, r.height - bottom_strip_h - pad)
        sv_w = max(1, r.width - hue_w - pad)
        sv_rect = Rect(r.x, r.y, sv_w, sv_h)
        hue_rect = Rect(r.x + sv_w + pad, r.y, hue_w, sv_h)
        preview_rect = Rect(r.x, r.y + sv_h + pad, r.width, preview_h)
        hex_rect = Rect(r.x, r.y + sv_h + pad + preview_h + pad, hex_w, hex_h)
        return sv_rect, hue_rect, preview_rect, hex_rect

    # ------------------------------------------------------------------
    # Gradient rendering
    # ------------------------------------------------------------------

    def _draw_sv_gradient(self, surface: pygame.Surface, sv_rect: Rect) -> None:
        w, h = sv_rect.width, sv_rect.height
        size = (w, h)
        if (
            self._sv_surface is None
            or self._sv_surface_hue != self._hue
            or self._sv_surface_size != size
        ):
            value_mask = self._build_sv_value_mask(w, h)
            self._sv_surface = self._build_sv_surface(w, h, self._hue, value_mask)
            self._sv_surface_hue = self._hue
            self._sv_surface_size = size
        surface.blit(self._sv_surface, (sv_rect.x, sv_rect.y))

    def _build_sv_value_mask(self, w: int, h: int) -> pygame.Surface:
        width = max(1, w)
        height = max(1, h)
        size = (width, height)
        if self._sv_value_mask is not None and self._sv_value_mask_size == size:
            return self._sv_value_mask

        value_column = pygame.Surface((1, height))
        for sy in range(height):
            value = round((1.0 - (sy / max(1, height - 1))) * 255.0)
            value_column.set_at((0, sy), (value, value, value))

        self._sv_value_mask = pygame.transform.scale(value_column, size)
        self._sv_value_mask_size = size
        return self._sv_value_mask

    @staticmethod
    def _build_sv_surface(w: int, h: int, hue: float, value_mask: pygame.Surface) -> pygame.Surface:
        width = max(1, w)
        height = max(1, h)

        sat_row = pygame.Surface((width, 1))
        for sx in range(width):
            sat = sx / max(1, width - 1)
            r, g, b = colorsys.hsv_to_rgb(hue, sat, 1.0)
            sat_row.set_at((sx, 0), (int(r * 255), int(g * 255), int(b * 255)))

        surf = pygame.transform.scale(sat_row, (width, height))
        surf.blit(value_mask, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        return surf

    def _draw_hue_strip(self, surface: pygame.Surface, hue_rect: Rect) -> None:
        width = max(1, hue_rect.width)
        height = max(1, hue_rect.height)
        size = (width, height)
        if self._hue_surface is None or self._hue_surface_size != size:
            self._hue_surface = self._build_hue_surface(width, height)
            self._hue_surface_size = size
        surface.blit(self._hue_surface, (hue_rect.x, hue_rect.y))

    @staticmethod
    def _build_hue_surface(w: int, h: int) -> pygame.Surface:
        width = max(1, w)
        height = max(1, h)
        hue_column = pygame.Surface((1, height))
        for sy in range(height):
            hue = sy / max(1, height - 1)
            r, g, b = colorsys.hsv_to_rgb(hue, 1.0, 1.0)
            hue_column.set_at((0, sy), (int(r * 255), int(g * 255), int(b * 255)))
        return pygame.transform.scale(hue_column, (width, height))

    # ------------------------------------------------------------------
    # Interaction helpers
    # ------------------------------------------------------------------

    def _update_sv_from_pos(self, pos: tuple[int, int], sv_rect: Rect) -> None:
        s = (pos[0] - sv_rect.x) / max(1, sv_rect.width - 1)
        v = 1.0 - (pos[1] - sv_rect.y) / max(1, sv_rect.height - 1)
        next_sat = max(0.0, min(1.0, s))
        next_val = max(0.0, min(1.0, v))
        if abs(next_sat - self._sat) < 1e-9 and abs(next_val - self._val) < 1e-9:
            return
        self._sat = next_sat
        self._val = next_val
        self._hex_text = self._rgb_to_hex(*self._hsv_to_rgb())
        self._hex_error = False
        self.invalidate()
        self._fire_change()

    def _update_hue_from_pos(self, pos: tuple[int, int], hue_rect: Rect) -> None:
        h = (pos[1] - hue_rect.y) / max(1, hue_rect.height - 1)
        next_hue = max(0.0, min(1.0, h))
        if abs(next_hue - self._hue) < 1e-9:
            return
        self._hue = next_hue
        self._sv_surface = None  # invalidate gradient cache
        self._hex_text = self._rgb_to_hex(*self._hsv_to_rgb())
        self._hex_error = False
        self.invalidate()
        self._fire_change()

    def _commit_hex(self) -> None:
        self._hex_editing = False
        text = self._hex_text.lstrip("#")
        try:
            if len(text) == 6:
                r = int(text[0:2], 16)
                g = int(text[2:4], 16)
                b = int(text[4:6], 16)
                h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
                self._hue = h
                self._sat = s
                self._val = v
                self._sv_surface = None
                self._hex_error = False
                self._fire_change()
            else:
                self._hex_error = True
        except ValueError:
            self._hex_error = True
        self.invalidate()

    def _fire_change(self) -> None:
        if self.on_change is not None:
            try:
                self.on_change(self._hsv_to_rgb())
            except Exception:
                pass

    def _hsv_to_rgb(self) -> tuple[int, int, int]:
        r, g, b = colorsys.hsv_to_rgb(self._hue, self._sat, self._val)
        return (int(r * 255), int(g * 255), int(b * 255))

    @staticmethod
    def _rgb_to_hex(r: int, g: int, b: int) -> str:
        return f"#{r:02x}{g:02x}{b:02x}"
