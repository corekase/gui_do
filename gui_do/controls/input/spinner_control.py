"""SpinnerControl — numeric input with increment/decrement buttons."""
from __future__ import annotations

from typing import TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ..base._text_edit_focus_base import _TextEditFocusBase
from ...events.value_change import ValueChangeReason
from ...theme.design_metrics import resolve_design_size

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme
    from ...theme.font_manager import _FontInstance

_BTN_W = 20
_H_PAD = 4
_BTN_GAP = 1    # design-pixel inset between/around the step buttons (PD-22)


class SpinnerControl(_TextEditFocusBase):
    """Numeric spinner with up/down buttons, keyboard, and scroll-wheel input.

    Supports both integer and float values.  Set ``decimals=0`` (the default)
    for integer-mode: the value and step are treated as integers.  Set
    ``decimals`` to a positive number to allow floating-point values displayed
    to that many decimal places.

    Usage::

        sp = SpinnerControl(
            "qty", Rect(10, 10, 120, 28),
            value=5, min_value=0, max_value=100, step=1,
        )
        sp.on_change = lambda v, reason: print("value:", v)
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        value: float = 0,
        *,
        min_value: float | None = None,
        max_value: float | None = None,
        step: float = 1,
        decimals: int = 0,
        on_change: Callable[[int | float, ValueChangeReason], None] | None = None,
    ) -> None:
        super().__init__(control_id, rect)
        self._min = min_value
        self._max = max_value
        self._step = step
        self._decimals = max(0, int(decimals))
        self.on_change = on_change
        self.tab_index = 0
        self._value = self._clamp(value)
        # Text editing state
        self._editing: bool = False
        self._edit_text: str = ""
        self._btn_font_role: str = "spinner.button"
        self._val_font_role: str = "spinner.value"
        self._arrow_cache: dict[tuple[int, tuple[int, int, int], str], pygame.Surface] = {}

    _BTN_FONT_SCALE: float = 0.875   # 14/16 — compact arrow glyphs
    _VAL_FONT_SCALE: float = 1.125   # 18/16 — slightly larger value display

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def value(self) -> int | float:
        return self._value

    @value.setter
    def value(self, v: float) -> None:
        self._set_value(v, ValueChangeReason.PROGRAMMATIC)

    def set_value(self, v: float) -> None:
        """Set value programmatically without firing on_change."""
        self._value = self._clamp(v)
        self._editing = False
        self.invalidate()

    def increment(self) -> None:
        self._set_value(self._value + self._step, ValueChangeReason.KEYBOARD)

    def decrement(self) -> None:
        self._set_value(self._value - self._step, ValueChangeReason.KEYBOARD)

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def accepts_focus(self) -> bool:
        return self.visible and self.enabled

    def update(self, dt_seconds: float) -> None:
        self._update_text_edit_blink(dt_seconds)

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if not self.visible or not self.enabled:
            return False

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1:
            pos = event.pos
            if pos is None or not self.rect.collidepoint(pos):
                if self._editing:
                    self._commit_edit()
                return False
            up_rect, down_rect = self._button_rects(theme)
            if up_rect.collidepoint(pos):
                self.increment()
                return True
            if down_rect.collidepoint(pos):
                self.decrement()
                return True
            # Click on text area — enter edit mode
            if not self._editing:
                self._editing = True
                self._edit_text = self._format_value(self._value)
                self.invalidate()
            return True

        if event.kind == EventType.MOUSE_WHEEL:
            pos = event.pos
            if pos is not None and self.rect.collidepoint(pos):
                if event.wheel_y > 0:
                    self.increment()
                else:
                    self.decrement()
                return True

        if event.kind == EventType.KEY_DOWN and self._focused and event.key is not None:
            return self._handle_key(event.key, event.mod)

        if event.kind == EventType.TEXT_INPUT and self._focused and self._editing:
            char = event.text or ""
            allowed = set("0123456789.-+")
            for ch in char:
                if ch in allowed:
                    self._edit_text += ch
            self.invalidate()
            return True

        return False

    def _handle_key(self, key: int, mod: int) -> bool:
        if key == pygame.K_UP:
            self._commit_edit()
            self.increment()
            return True
        if key == pygame.K_DOWN:
            self._commit_edit()
            self.decrement()
            return True
        if key == pygame.K_RETURN or key == pygame.K_KP_ENTER:
            if self._editing:
                self._commit_edit()
            return True
        if key == pygame.K_ESCAPE:
            self._editing = False
            self.invalidate()
            return True
        if self._editing and key == pygame.K_BACKSPACE:
            self._edit_text = self._edit_text[:-1]
            self.invalidate()
            return True
        return False

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        if not self.visible:
            return
        r = self.rect

        # Design-pixel chrome resolves with the theme (PD-22): corner radii,
        # the border hairline and the button insets. Identity keeps the raw values.
        corner = resolve_design_size(theme, 3)
        btn_corner = resolve_design_size(theme, 2)
        hairline = resolve_design_size(theme, 1)

        # Background
        if self._focused:
            bg = getattr(theme, "input_focused", getattr(theme, "input_bg", (45, 45, 60)))
        else:
            bg = getattr(theme, "input_bg", (40, 40, 40))
        pygame.draw.rect(surface, bg, r, border_radius=corner)

        border_color = getattr(theme, "border", (80, 80, 80))
        pygame.draw.rect(surface, border_color, r, width=hairline, border_radius=corner)

        up_rect, down_rect = self._button_rects(theme)

        # Button backgrounds
        btn_bg = getattr(theme, "button_bg", (60, 60, 70))
        pygame.draw.rect(surface, btn_bg, up_rect, border_radius=btn_corner)
        pygame.draw.rect(surface, btn_bg, down_rect, border_radius=btn_corner)

        # Arrow symbols
        if theme is None or not hasattr(theme, "fonts") or theme.fonts is None:
            raise RuntimeError("SpinnerControl requires a non-None theme with a valid 'fonts' attribute. Ensure theme is passed everywhere this control is used.")
        text_color = theme.text
        font = theme.fonts.font_instance(self._btn_font_role, size=theme.fonts.scaled_size(self._BTN_FONT_SCALE))
        up_surf = self._get_arrow_surface(font, text_color, "▲")
        dn_surf = self._get_arrow_surface(font, text_color, "▼")
        surface.blit(
            up_surf,
            (
                up_rect.centerx - up_surf.get_width() // 2,
                up_rect.centery - up_surf.get_height() // 2,
            ),
        )
        surface.blit(
            dn_surf,
            (
                down_rect.centerx - dn_surf.get_width() // 2,
                down_rect.centery - dn_surf.get_height() // 2,
            ),
        )

        # Value text
        display = self._edit_text if self._editing else self._format_value(self._value)
        if self._editing and self._cursor_visible:
            display = display + "|"
        val_font = theme.fonts.font_instance(self._val_font_role, size=theme.fonts.scaled_size(self._VAL_FONT_SCALE))
        val_surf = val_font.render(display, True, text_color)
        # Text area tracks the resolved button width: the text clip and the paint
        # must agree with the buttons the draw resolves above.
        h_pad = resolve_design_size(theme, _H_PAD)
        btn_w = resolve_design_size(theme, _BTN_W)
        text_x = r.x + h_pad
        text_y = r.centery - val_surf.get_height() // 2
        # Clip text area
        clip = surface.get_clip()
        text_gap = resolve_design_size(theme, 2)
        text_rect = Rect(r.x, r.y, r.width - btn_w * 2 - text_gap, r.height)
        surface.set_clip(text_rect.clip(clip) if clip else text_rect)
        surface.blit(val_surf, (text_x, text_y))
        surface.set_clip(clip)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _button_rects(self, theme: ColorTheme | None = None) -> tuple[Rect, Rect]:
        """Spinner button rects in the caller's space (design with no theme).

        The draw and the hit path must resolve the button width the same way, or
        the painted buttons and their hit zones disagree once the display scale
        departs from 1.0. The 1px insets between/around the buttons are design
        chrome too (PD-22) and resolve with the width.
        """
        r = self.rect
        btn_w = _BTN_W if theme is None else resolve_design_size(theme, _BTN_W)
        gap = _BTN_GAP if theme is None else resolve_design_size(theme, _BTN_GAP)
        up = Rect(r.right - btn_w * 2, r.y + gap, btn_w - gap, r.height // 2 - gap)
        dn = Rect(r.right - btn_w * 2, r.y + r.height // 2, btn_w - gap, r.height - r.height // 2 - gap)
        return up, dn

    def _get_arrow_surface(self, font: _FontInstance, color: tuple[int, int, int], label: str) -> pygame.Surface:
        cache_key = (font.point_size, color, label)
        cached = self._arrow_cache.get(cache_key)
        if cached is not None:
            return cached
        rendered = font.render(label, True, color)
        self._arrow_cache[cache_key] = rendered
        return rendered

    def _clamp(self, v: float) -> int | float:
        result = float(v)
        if self._min is not None:
            result = max(float(self._min), result)
        if self._max is not None:
            result = min(float(self._max), result)
        if self._decimals == 0:
            return round(result)
        return round(result, self._decimals)

    def _format_value(self, v: float) -> str:
        if self._decimals == 0:
            return str(int(v))
        return f"{v:.{self._decimals}f}"

    def _set_value(self, v: float, reason: ValueChangeReason) -> None:
        new_val = self._clamp(v)
        if new_val == self._value:
            return
        self._value = new_val
        self._editing = False
        self.invalidate()
        if self.on_change is not None:
            try:
                self.on_change(self._value, reason)
            except Exception:
                pass

    def _commit_edit(self) -> None:
        if not self._editing:
            return
        self._editing = False
        try:
            parsed: int | float = (
                int(self._edit_text) if self._decimals == 0 else float(self._edit_text)
            )
            self._set_value(parsed, ValueChangeReason.KEYBOARD)
        except (ValueError, OverflowError):
            pass
        self.invalidate()
