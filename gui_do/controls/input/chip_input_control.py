"""ChipInputControl — multi-value tag input with add/remove chip affordances."""
from __future__ import annotations

from typing import TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ..base.ui_node import UiNode
from ...events.gui_event import EventType, GuiEvent
from ...theme.design_metrics import measure_text_width
from ..base._hit_space import draw_ratio, to_drawn_space

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import Theme

# Ratios relative to the default font size.
_FONT_SCALE: float = 1.0            # chip label size ratio
_CHIP_PAD_X_RATIO: float = 0.375   # horizontal padding inside each chip
_CHIP_PAD_Y_RATIO: float = 0.1875  # vertical padding inside each chip (tight)
_CHIP_GAP: int = 4                   # gap between chips (px, not scaled)
_CHIP_CLOSE_RATIO: float = 0.875    # close-button width ratio (relative to font size)
_CHIP_CORNER: int = 4               # border-radius for chip rect (px, not scaled)
_INPUT_MIN_W_RATIO: float = 3.75   # minimum input field width ratio
_INPUT_FONT_SCALE: float = _FONT_SCALE  # keep typed text size aligned with chip labels
_FALLBACK_FONT_SIZE: int = 16      # design default used when no theme is supplied
_CHIP_EDGE_PAD: int = 4            # left inset before the first chip (design px)

_CHIP_BG: tuple[int, int, int] = (58, 82, 118)
_CHIP_BG_DISABLED: tuple[int, int, int] = (72, 78, 88)
_CHIP_TEXT: tuple[int, int, int] = (244, 248, 252)
_CHIP_TEXT_DISABLED: tuple[int, int, int] = (210, 216, 226)
_INPUT_BG: tuple[int, int, int] = (28, 31, 37)
_INPUT_BG_FOCUSED: tuple[int, int, int] = (40, 45, 54)
_INPUT_TEXT: tuple[int, int, int] = (238, 243, 249)
_INPUT_PLACEHOLDER: tuple[int, int, int] = (150, 156, 168)


class ChipInputControl(UiNode):
    """Multi-value tag/chip input control.

    Each entered value is rendered as a removable "chip".  Typing in the
    embedded text field and pressing Enter (or a configurable separator key)
    adds a new chip.  Clicking the × on a chip removes it.

    Usage::

        chips = ChipInputControl(
            "tags", Rect(0, 0, 300, 36),
            values=["python", "pygame"],
            placeholder="Add tag…",
            on_change=lambda vals: print(vals),
        )
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        values: list[str] | None = None,
        placeholder: str = "Add…",
        max_values: int = 20,
        separator_keys: list[int] | None = None,
        on_change: Callable[[list[str]], None] | None = None,
        font_role: str = "body",
    ) -> None:
        super().__init__(control_id, rect)
        self._values: list[str] = list(values or [])
        self._placeholder = placeholder
        self._max_values = max(1, int(max_values))
        self._separator_keys = (
            separator_keys or [pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_COMMA]
        )
        self._on_change = on_change
        self._font_role = font_role
        self._edit_text: str = ""
        # Route Enter keys through handle_event instead of generic focus
        # activation so both main Enter and keypad Enter commit chips.
        self.key_activatable = False
        self._cursor_visible = True
        self._cursor_timer = 0.0
        # Track per-chip close-button rects (rebuilt on draw)
        self._chip_close_rects: list[Rect | None] = []
        # Space the last draw laid the close buttons out in (see handle_event).
        self._drawn_zoom: float = 1.0
        self._drawn_rect: Rect | None = None
        self.tab_index = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def values(self) -> list[str]:
        return list(self._values)

    def set_values(self, values: list[str]) -> None:
        self._values = list(values)
        self._chip_close_rects = []
        self.invalidate()

    def add_value(self, value: str) -> bool:
        """Add a value if not a duplicate and within max_values.  Returns True if added."""
        stripped = value.strip()
        if not stripped or stripped in self._values or len(self._values) >= self._max_values:
            return False
        self._values.append(stripped)
        self._chip_close_rects = []
        if self._on_change:
            self._on_change(list(self._values))
        self.invalidate()
        return True

    def remove_value(self, value: str) -> bool:
        if value in self._values:
            self._values.remove(value)
            self._chip_close_rects = []
            if self._on_change:
                self._on_change(list(self._values))
            self.invalidate()
            return True
        return False

    def clear(self) -> None:
        self._values.clear()
        self._edit_text = ""
        self._chip_close_rects = []
        if self._on_change:
            self._on_change([])
        self.invalidate()

    @property
    def edit_text(self) -> str:
        return self._edit_text

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def accepts_focus(self) -> bool:
        return self.visible and self.enabled

    def on_focus_changed(self, is_focused: bool) -> None:
        """Enable text input when focused, disable when unfocused."""
        if is_focused:
            try:
                pygame.key.start_text_input()
                pygame.key.set_text_input_rect(self.rect)
            except Exception:
                pass
        else:
            try:
                pygame.key.stop_text_input()
            except Exception:
                pass

    def _on_enabled_changed(self, old_enabled: bool, new_enabled: bool) -> None:
        super()._on_enabled_changed(old_enabled, new_enabled)

    def _on_visibility_changed(self, old_visible: bool, new_visible: bool) -> None:
        super()._on_visibility_changed(old_visible, new_visible)

    def update(self, dt_seconds: float) -> None:
        if not self._focused:
            return
        self._cursor_timer += dt_seconds
        if self._cursor_timer >= 0.5:
            self._cursor_timer -= 0.5
            self._cursor_visible = not self._cursor_visible
            self.invalidate()

    def handle_event(
        self,
        event: GuiEvent,
        app: GuiApplication,
        theme: Theme | None = None,
    ) -> bool:
        if not self.visible or not self.enabled:
            return False

        pos = event.pos

        # Click on chip close button
        if event.is_mouse_down(1) and pos is not None:
            point = to_drawn_space(self, pos, self._drawn_zoom)
            if point is not None and self._chip_close_rects:
                close_rects = self._chip_close_rects
            else:
                point = (int(pos[0]), int(pos[1]))
                close_rects = self._close_layout(theme)
            for idx, close_rect in enumerate(close_rects):
                if close_rect and close_rect.collidepoint(point):
                    self._values.pop(idx)
                    self._chip_close_rects = []
                    if self._on_change:
                        self._on_change(list(self._values))
                    self.invalidate()
                    return True
            if self.rect.collidepoint(pos):
                return True  # claim focus

        # Keyboard input
        if event.kind == EventType.KEY_DOWN and self._focused:
            key = event.key
            if key in self._separator_keys:
                if self._edit_text.strip():
                    self.add_value(self._edit_text)
                    self._edit_text = ""
                    self.invalidate()
                return True
            # Consume space on key-down so it does not propagate to global or
            # scene-level key handlers; actual character insertion occurs via
            # the corresponding TEXT_INPUT event.
            if key == pygame.K_SPACE:
                return True
            if key == pygame.K_BACKSPACE:
                if self._edit_text:
                    self._edit_text = self._edit_text[:-1]
                elif self._values:
                    self._values.pop()
                    self._chip_close_rects = []
                    if self._on_change:
                        self._on_change(list(self._values))
                self.invalidate()
                return True

        if event.kind == EventType.TEXT_INPUT and self._focused:
            char = event.text or ""
            if not char:
                return False
            is_comma_separator = (char == "," and pygame.K_COMMA in self._separator_keys)
            is_enter_separator = (
                char in ("\r", "\n")
                and (
                    pygame.K_RETURN in self._separator_keys
                    or pygame.K_KP_ENTER in self._separator_keys
                )
            )
            if is_comma_separator or is_enter_separator:
                if self._edit_text.strip():
                    self.add_value(self._edit_text)
                    self._edit_text = ""
                    self.invalidate()
                return True
            self._edit_text += char
            self.invalidate()
            return True

        return False

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        r = self.rect
        chip_font_size, input_font_size, pad_x, close_w, _chip_h = self._chip_metrics(theme)
        chip_rects = self._chip_layout(theme)
        # Draw-space copy for diagnostics only: hit-testing re-derives the layout
        # in the space the event arrives in (see _chip_layout); the theme-aware
        # fallback is what a scene-level display scale relies on.
        self._chip_close_rects = self._close_layout(theme)
        self._drawn_zoom = draw_ratio(theme)
        self._drawn_rect = Rect(r)

        # Background
        if not self.enabled:
            bg = theme.dark
        elif self._focused:
            bg = theme.light
        else:
            bg = theme.medium
        pygame.draw.rect(surface, bg, r)
        border_color = theme.highlight if self._focused else theme.dark
        # Hairline borders and the design-pixel edge inset resolve through the
        # draw ratio; the chip gap/corner stay unscaled by design (commented).
        chip_ratio = draw_ratio(theme)
        hairline = max(1, round(1 * chip_ratio))
        edge_pad = max(1, round(_CHIP_EDGE_PAD * chip_ratio))
        pygame.draw.rect(surface, border_color, r, hairline)

        for val, chip_rect in zip(self._values, chip_rects):
            chip_color = _CHIP_TEXT if self.enabled else _CHIP_TEXT_DISABLED
            chip_surf = theme.render_text(
                val,
                role=self._font_role,
                size=chip_font_size,
                color=chip_color,
            )

            chip_bg = _CHIP_BG_DISABLED if not self.enabled else _CHIP_BG
            pygame.draw.rect(surface, chip_bg, chip_rect, border_radius=_CHIP_CORNER)
            pygame.draw.rect(surface, theme.dark, chip_rect, hairline, border_radius=_CHIP_CORNER)
            text_cy = chip_rect.top + (chip_rect.height - chip_surf.get_height()) // 2
            surface.blit(chip_surf, (chip_rect.left + pad_x, text_cy))

            # Close button (only when enabled)
            close_rect = Rect(chip_rect.right - close_w, chip_rect.top, close_w, chip_rect.height)
            if self.enabled:
                cx_mid = close_rect.left + close_rect.width // 2
                cy_mid = close_rect.top + close_rect.height // 2
                d = max(3, close_w // 4)
                pygame.draw.line(
                    surface,
                    _CHIP_TEXT,
                    (cx_mid - d, cy_mid - d),
                    (cx_mid + d, cy_mid + d),
                    2,
                )
                pygame.draw.line(
                    surface,
                    _CHIP_TEXT,
                    (cx_mid + d, cy_mid - d),
                    (cx_mid - d, cy_mid + d),
                    2,
                )

        x = chip_rects[-1].right + _CHIP_GAP if chip_rects else r.left + edge_pad

        # Input field area
        if self._edit_text:
            input_surf = theme.render_text(
                self._edit_text,
                role=self._font_role,
                size=input_font_size,
                color=_INPUT_TEXT,
            )
            input_y = r.top + (r.height - input_surf.get_height()) // 2
            surface.blit(input_surf, (x, input_y))
            cursor_x = x + input_surf.get_width()
        else:
            if not self._focused:
                ph_surf = theme.render_text(
                    self._placeholder,
                    role=self._font_role,
                    size=input_font_size,
                    color=_INPUT_PLACEHOLDER,
                )
                ph_y = r.top + (r.height - ph_surf.get_height()) // 2
                surface.blit(ph_surf, (x, ph_y))
            cursor_x = x

        if self._focused and self._cursor_visible and self.enabled:
            cursor_top = max(r.top + 2, r.top + (r.height - input_font_size) // 2)
            cursor_bottom = min(r.bottom - 3, cursor_top + input_font_size)
            pygame.draw.line(
                surface,
                _INPUT_TEXT,
                (cursor_x, cursor_top),
                (cursor_x, cursor_bottom),
                1,
            )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _chip_metrics(self, theme: Theme | None = None) -> tuple[int, int, int, int, int]:
        """(chip font, input font, chip padding, close width, chip height).

        Measured for the space ``self.rect`` is currently in: ``theme=None`` means
        window (design) space, where event dispatch delivers the pointer, so no
        draw ratio may be applied.
        """
        if theme is None:
            chip_font = max(8, round(_FALLBACK_FONT_SIZE * _FONT_SCALE))
            input_font = max(8, round(_FALLBACK_FONT_SIZE * _INPUT_FONT_SCALE))
            return (
                chip_font,
                input_font,
                max(3, round(_FALLBACK_FONT_SIZE * _CHIP_PAD_X_RATIO)),
                max(10, round(_FALLBACK_FONT_SIZE * _CHIP_CLOSE_RATIO)),
                self._chip_height(
                    chip_font,
                    max(2, round(_FALLBACK_FONT_SIZE * _CHIP_PAD_Y_RATIO)),
                ),
            )
        fonts = theme.fonts
        chip_font = fonts.scaled_size(_FONT_SCALE)
        pad_y = max(2, fonts.scaled_size(_CHIP_PAD_Y_RATIO))
        return (
            chip_font,
            fonts.scaled_size(_INPUT_FONT_SCALE),
            max(3, fonts.scaled_size(_CHIP_PAD_X_RATIO)),
            max(10, fonts.scaled_size(_CHIP_CLOSE_RATIO)),
            self._chip_height(chip_font, pad_y),
        )

    @staticmethod
    def _chip_height(font_size: int, pad_y: int) -> int:
        return font_size + pad_y * 2

    def _chip_layout(self, theme: Theme | None = None) -> list[Rect]:
        """Chip rects, laid out in the rect space of ``self.rect``.

        Derived on demand rather than cached across draws: a render-zoomed window
        re-places this control's rect for the duration of a draw, so rects built
        during that draw describe canvas space and must never be compared with an
        event point, which the window maps into window space.
        """
        chip_font, _input_font, pad_x, close_w, chip_h = self._chip_metrics(theme)
        font = (
            theme.fonts.font_instance(self._font_role, size=chip_font)
            if theme is not None
            else None
        )
        y = self.rect.top + (self.rect.height - chip_h) // 2
        # The edge inset is design px (commented as such); resolve it like the
        # other metrics so the layout and the paint agree at display scale != 1.
        edge_pad = (
            _CHIP_EDGE_PAD
            if theme is None
            else max(1, round(_CHIP_EDGE_PAD * draw_ratio(theme)))
        )
        x = self.rect.left + edge_pad
        chips: list[Rect] = []
        for val in self._values:
            label_w = measure_text_width(font, val, chip_font)
            chip_w = label_w + pad_x * 2 + close_w
            chips.append(Rect(x, y, chip_w, chip_h))
            x += chip_w + _CHIP_GAP
        return chips

    def _close_layout(self, theme: Theme | None = None) -> list[Rect | None]:
        """Per-chip close-button rects (``None`` when the control is disabled)."""
        _chip_font, _input_font, _pad_x, close_w, _chip_h = self._chip_metrics(theme)
        close_rects: list[Rect | None] = []
        for chip_rect in self._chip_layout(theme):
            if self.enabled:
                close_rects.append(
                    Rect(chip_rect.right - close_w, chip_rect.top, close_w, chip_rect.height),
                )
            else:
                close_rects.append(None)
        return close_rects
