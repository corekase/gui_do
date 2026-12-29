"""DatePickerControl — date entry field with a top-most calendar popup.

The field displays the selected date in ISO format (YYYY-MM-DD). Clicking the
calendar icon (or the field) opens the popup as a scene-level overlay: it is
drawn above the whole scene graph on an opaque panel, and stays active until
either a click outside the popup or a selection inside it dismisses it. A click
inside the popup may dismiss it (day selection) or modify it (month
navigation); a click outside always dismisses it.

Popup geometry resolves from the popup's scaled theme (display scale × window
zoom) — the same source its draw and hit paths use — so the calendar paints at
the size it is hit-tested at on any resolution.

Usage::

    picker = DatePickerControl(
        "birthday", Rect(0, 0, 180, 30),
        value=date(2026, 1, 1),
        on_change=lambda d: print(d),
    )
"""
from __future__ import annotations

import calendar
from collections import OrderedDict
from datetime import date
from typing import TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ..base.ui_node import UiNode
from ..base._hit_space import display_rect, display_scale, draw_ratio
from ...events.gui_event import EventType, GuiEvent

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme
    from ...theme.font_manager import FontManager, _FontInstance

# All calendar geometry is computed from the active font size so the picker
# scales with the application's typographic settings.
_FONT_SCALE: float = 0.875         # date text size ratio (slightly smaller — fits 7 columns)
_FIELD_H_RATIO: float = 1.875     # height of the text field relative to font size
_BTN_W_RATIO: float = 1.75        # calendar-icon button width ratio
_CAL_HEADER_H_RATIO: float = 1.5  # calendar header row height ratio
_DAY_LABEL_H_RATIO: float = 1.25  # day-of-week label row height ratio
_CELL_W_RATIO: float = 1.75       # calendar cell width (cols = 7, so total = 7 * ratio * font_size)
_CELL_H_RATIO: float = 1.5        # calendar cell height ratio
_CAL_NAV_BTN_W_RATIO: float = 1.5 # prev/next navigation button width ratio

_DAY_NAMES = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")
_TEXT_CACHE_LIMIT = 256
_OVERLAY_ID_PREFIX = "__datepicker_overlay__"


def _overlay_id(control_id: str) -> str:
    return f"{_OVERLAY_ID_PREFIX}{control_id}"


def _calendar_dims(fonts: FontManager | None) -> tuple[int, int, int, int, int]:
    """Resolve (header_h, day_lbl_h, cell_w, cell_h, font_size) from *fonts*.

    Single geometry authority shared by the popup panel sizing, the calendar
    draw and the calendar hit paths, so paint and hit agree at any scale.
    ``fonts`` None keeps the design-estimate contract for themeless callers.
    """
    font_size = fonts.scaled_size(_FONT_SCALE) if fonts is not None else 14
    header_h = max(20, round(font_size * _CAL_HEADER_H_RATIO))
    day_lbl_h = max(14, round(font_size * _DAY_LABEL_H_RATIO))
    cell_w = max(16, round(font_size * _CELL_W_RATIO))
    cell_h = max(14, round(font_size * _CELL_H_RATIO))
    return header_h, day_lbl_h, cell_w, cell_h, font_size


class DatePickerCalendarControl(UiNode):
    """The calendar grid content hosted inside the date-picker popup overlay.

    Owns the shown-month navigation state and the day hover; selection is
    delegated to the owning :class:`DatePickerControl` (which clamps, notifies
    and dismisses the popup). Geometry resolves from the theme the overlay
    draws/routes with — the same scaled theme used for the panel sizing — so
    paint and hit agree at any display scale.
    """

    def __init__(self, control_id: str, rect: Rect, *, owner: DatePickerControl) -> None:
        super().__init__(control_id, rect)
        self._owner = owner
        self._nav_year = owner.value.year
        self._nav_month = owner.value.month
        self._hovered_day: int | None = None
        self._text_cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()
        # The popup is mouse-driven; the field owns keyboard focus.
        self.tab_index = -1

    def accepts_focus(self) -> bool:
        return False

    def sync_nav(self, year: int, month: int) -> None:
        """Follow an external value change while the popup is showing."""
        self._nav_year = year
        self._nav_month = month
        self.invalidate()

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if not self.visible or not self.enabled:
            return False
        pos = event.pos
        if event.is_mouse_motion() and pos is not None:
            self._update_hover(pos, theme)
            return False
        if event.is_mouse_down(1) and pos is not None and self.rect.collidepoint(pos):
            fonts = theme.fonts if (theme is not None and hasattr(theme, "fonts")) else None
            header_h, _day_lbl_h, _cell_w, _cell_h, font_size = _calendar_dims(fonts)
            nav_w = max(16, round(font_size * _CAL_NAV_BTN_W_RATIO))
            prev_rect = Rect(self.rect.left, self.rect.top, nav_w, header_h)
            next_rect = Rect(self.rect.right - nav_w, self.rect.top, nav_w, header_h)
            if prev_rect.collidepoint(pos):
                self._nav_prev()
                return True
            if next_rect.collidepoint(pos):
                self._nav_next()
                return True
            day = self._pos_to_day(pos, theme)
            if day is not None:
                try:
                    self._owner._select_date(date(self._nav_year, self._nav_month, day))
                except ValueError:
                    pass
            return True
        return False

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        if not self.visible:
            return
        header_h, day_lbl_h, cell_w, cell_h, font_size = _calendar_dims(theme.fonts)
        cr = Rect(self.rect)
        pygame.draw.rect(surface, theme.background, cr)
        pygame.draw.rect(surface, theme.dark, cr, 1)

        # Header with month/year and navigation
        hdr_rect = Rect(cr.left, cr.top, cr.width, header_h)
        pygame.draw.rect(surface, theme.medium, hdr_rect)
        lbl = f"< {calendar.month_abbr[self._nav_month]} {self._nav_year} >"
        font = theme.fonts.font_instance(self._owner._font_role, size=font_size)
        hdr_surf = self._get_cached_text_surface(font, lbl, theme.text)
        hx = cr.left + (cr.width - hdr_surf.get_width()) // 2
        hy = cr.top + (header_h - hdr_surf.get_height()) // 2
        surface.blit(hdr_surf, (hx, hy))

        # Day-name row
        for col, name in enumerate(_DAY_NAMES):
            dn_surf = self._get_cached_text_surface(font, name, theme.dark)
            dx = cr.left + col * cell_w + (cell_w - dn_surf.get_width()) // 2
            dy = cr.top + header_h + (day_lbl_h - dn_surf.get_height()) // 2
            surface.blit(dn_surf, (dx, dy))

        # Day cells
        owner_value = self._owner.value
        grid_top = cr.top + header_h + day_lbl_h
        cal_matrix = calendar.monthcalendar(self._nav_year, self._nav_month)
        today = date.today()
        for row, week in enumerate(cal_matrix):
            for col, day in enumerate(week):
                if day == 0:
                    continue
                cell_rect = Rect(cr.left + col * cell_w, grid_top + row * cell_h, cell_w, cell_h)
                is_selected = (day == owner_value.day and
                               self._nav_year == owner_value.year and
                               self._nav_month == owner_value.month)
                is_today = (date(self._nav_year, self._nav_month, day) == today)
                is_hovered = day == self._hovered_day

                if is_selected:
                    pygame.draw.rect(surface, theme.highlight, cell_rect)
                elif is_hovered:
                    pygame.draw.rect(surface, theme.light, cell_rect)

                if is_selected:
                    day_color = theme.background
                elif is_today:
                    day_color = theme.dark
                else:
                    day_color = theme.text
                day_surf = self._get_cached_text_surface(font, str(day), day_color)
                dx = cell_rect.left + (cell_rect.width - day_surf.get_width()) // 2
                dy = cell_rect.top + (cell_rect.height - day_surf.get_height()) // 2
                surface.blit(day_surf, (dx, dy))
                if is_today and not is_selected:
                    pygame.draw.rect(surface, theme.highlight, cell_rect, 1)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _update_hover(self, pos: tuple, theme: ColorTheme | None) -> None:
        day = self._pos_to_day(pos, theme)
        if day != self._hovered_day:
            self._hovered_day = day
            self.invalidate()

    def _nav_prev(self) -> None:
        if self._nav_month == 1:
            self._nav_month = 12
            self._nav_year -= 1
        else:
            self._nav_month -= 1
        self.invalidate()

    def _nav_next(self) -> None:
        if self._nav_month == 12:
            self._nav_month = 1
            self._nav_year += 1
        else:
            self._nav_month += 1
        self.invalidate()

    def _pos_to_day(self, pos: tuple, theme: ColorTheme | None) -> int | None:
        """Return the 1-based day under ``pos``, or ``None``."""
        fonts = theme.fonts if (theme is not None and hasattr(theme, "fonts")) else None
        header_h, day_lbl_h, cell_w, cell_h, _font_size = _calendar_dims(fonts)
        grid_top = self.rect.top + header_h + day_lbl_h
        rel_x = pos[0] - self.rect.left
        rel_y = pos[1] - grid_top
        if rel_x < 0 or rel_y < 0:
            return None
        col = rel_x // cell_w
        row = rel_y // cell_h
        if col >= 7 or row >= 6:
            return None
        cal_matrix = calendar.monthcalendar(self._nav_year, self._nav_month)
        if row >= len(cal_matrix):
            return None
        day = cal_matrix[row][col]
        return day if day != 0 else None

    def _get_cached_text_surface(self, font: _FontInstance, text: str, color: tuple[int, int, int]) -> pygame.Surface:
        cache_key = (font.point_size, text, color)
        cached = self._text_cache.get(cache_key)
        if cached is not None:
            self._text_cache.move_to_end(cache_key)
            return cached
        rendered = font.render(text, True, color)
        self._text_cache[cache_key] = rendered
        if len(self._text_cache) > _TEXT_CACHE_LIMIT:
            self._text_cache.popitem(last=False)
        return rendered


class DatePickerControl(UiNode):
    """Date input field with a top-most calendar popup overlay.

    The field displays the selected date in ISO format (YYYY-MM-DD). Clicking
    the calendar icon (or the field) opens the popup as a scene-level overlay
    (``OverlayManager``): it paints above the whole scene graph on an opaque
    panel, and stays active until a click outside the popup or a selection
    inside it dismisses it.
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        value: date | None = None,
        min_date: date | None = None,
        max_date: date | None = None,
        on_change: Callable[[date], None] | None = None,
        font_role: str = "body",
    ) -> None:
        super().__init__(control_id, rect)
        self._value: date = value or date.today()
        self._min_date = min_date
        self._max_date = max_date
        self._on_change = on_change
        self._font_role = font_role
        self._open = False
        # Popup overlay state — the panel is rebuilt on every open.
        self._popup_app: GuiApplication | None = None
        self._popup_cal: DatePickerCalendarControl | None = None
        #: Position of the click that dismissed the popup via outside-click
        #: routing, so the field toggle can consume that same click instead of
        #: immediately reopening the popup.
        self._popup_dismiss_pos: tuple[int, int] | None = None
        self._closing_internally = False
        # Hover state
        self._btn_hovered = False
        self._field_hovered = False
        self._text_cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()
        self.tab_index = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def value(self) -> date:
        return self._value

    @value.setter
    def value(self, v: date) -> None:
        if not isinstance(v, date):
            raise TypeError("value must be a datetime.date instance")
        v = self._clamp(v)
        if self._value == v:
            return
        self._value = v
        cal = self._popup_cal
        if cal is not None:
            cal.sync_nav(v.year, v.month)
        self.invalidate()

    def set_value(self, v: date) -> None:
        self.value = v

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self, app: GuiApplication | None = None) -> None:
        """Open the popup. *app* hosts the overlay; without one the open state
        is recorded but no overlay is shown (field-only fallback)."""
        target = app if app is not None else self._popup_app
        if target is None or getattr(target, "overlay", None) is None:
            if not self._open:
                self._open = True
                self.invalidate()
            return
        oid = _overlay_id(self.control_id)
        if self._open and target.overlay.has_overlay(oid):
            return
        self._popup_app = target
        self._popup_dismiss_pos = None
        self._open = True
        self.invalidate()
        self._show_popup(target)

    def close(self, app: GuiApplication | None = None) -> None:
        target = app if app is not None else self._popup_app
        self._open = False
        self._popup_dismiss_pos = None
        self._popup_cal = None
        self._popup_app = None
        if target is not None and getattr(target, "overlay", None) is not None:
            self._closing_internally = True
            try:
                target.overlay.hide(_overlay_id(self.control_id))
            finally:
                self._closing_internally = False
        self.invalidate()

    # ------------------------------------------------------------------
    # Popup overlay
    # ------------------------------------------------------------------

    def _show_popup(self, app: GuiApplication) -> None:
        from ..composite.overlay_panel_control import OverlayPanelControl

        overlay = getattr(app, "overlay", None)
        if overlay is None:
            return
        # The popup belongs to the window/display that opened it: geometry and
        # text resolve through the scaled theme handed to ``show`` (the same
        # theme the overlay draws and routes clicks with), so the panel is
        # sized to exactly what the calendar paints at.
        scale = display_scale(self)
        theme_obj = getattr(app, "theme", None)
        popup_theme: object | None
        if theme_obj is None:
            popup_theme = None
        elif hasattr(theme_obj, "scaled"):
            popup_theme = theme_obj.scaled(scale)
        else:
            popup_theme = theme_obj
        fonts = getattr(popup_theme, "fonts", None) if popup_theme is not None else None
        header_h, day_lbl_h, cell_w, cell_h, _font_size = _calendar_dims(fonts)
        cal_w = cell_w * 7
        cal_h = header_h + day_lbl_h + cell_h * 6
        field_h, _btn_w = self._field_dims(fonts)

        dr = display_rect(self)
        anchor = Rect(dr.left, dr.top, dr.width, max(1, field_h))
        pos = overlay.anchor_position((cal_w, cal_h), anchor, side="below", align="left")
        panel_rect = Rect(int(pos[0]), int(pos[1]), cal_w, cal_h)

        panel = OverlayPanelControl(_overlay_id(self.control_id) + "_panel", panel_rect)
        cal = DatePickerCalendarControl(
            _overlay_id(self.control_id) + "_cal", panel_rect, owner=self
        )
        panel.children.append(cal)
        cal.parent = panel
        self._popup_cal = cal

        overlay.show(
            _overlay_id(self.control_id),
            panel,
            theme=popup_theme,
            dismiss_on_outside_click=True,
            dismiss_on_escape=True,
            dismiss_on_focus_lost=True,
            focus_owner_id=self.control_id,
            on_dismiss=self._on_overlay_dismiss,
        )

    def _on_overlay_dismiss(self) -> None:
        if self._closing_internally:
            self._open = False
            return
        # Manager-driven dismissal (outside click / escape / focus loss).
        self._open = False
        self._popup_cal = None
        pos = None
        app = self._popup_app
        if app is not None:
            pointer = getattr(getattr(app, "input_state", None), "pointer_pos", None)
            if isinstance(pointer, tuple) and len(pointer) == 2:
                pos = (int(pointer[0]), int(pointer[1]))
        self._popup_dismiss_pos = pos
        self.invalidate()

    def _select_date(self, d: date) -> None:
        """Apply a calendar selection: clamp, notify, dismiss the popup."""
        old = self._value
        self.value = d
        if old != self._value and self._on_change is not None:
            self._on_change(self._value)
        self.close()

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def accepts_focus(self) -> bool:
        return self.visible and self.enabled

    def reconcile_hover(self, wants_hover: bool) -> None:
        if not wants_hover:
            changed = self._btn_hovered or self._field_hovered
            self._btn_hovered = False
            self._field_hovered = False
            if changed:
                self.invalidate()

    def on_focus_changed(self, is_focused: bool) -> None:
        if is_focused:
            return
        changed = self._open
        self.close()
        if changed:
            self.invalidate()

    def _on_enabled_changed(self, old_enabled: bool, new_enabled: bool) -> None:
        self._btn_hovered = False
        self._field_hovered = False
        self.close()
        super()._on_enabled_changed(old_enabled, new_enabled)

    def _on_visibility_changed(self, old_visible: bool, new_visible: bool) -> None:
        self._btn_hovered = False
        self._field_hovered = False
        self.close()
        super()._on_visibility_changed(old_visible, new_visible)

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if not self.visible or not self.enabled:
            self.close(app)
            return False

        fonts = theme.fonts if (theme is not None and hasattr(theme, "fonts")) else None
        field_h, btn_w = self._field_dims(fonts)
        field_rect = Rect(self.rect.left, self.rect.top, self.rect.width - btn_w, field_h)
        btn_rect = Rect(self.rect.right - btn_w, self.rect.top, btn_w, field_h)
        pos = event.pos

        if event.is_mouse_motion() and pos is not None:
            new_fld = field_rect.collidepoint(pos)
            new_btn = btn_rect.collidepoint(pos)
            if new_fld != self._field_hovered or new_btn != self._btn_hovered:
                self._field_hovered = new_fld
                self._btn_hovered = new_btn
                self.invalidate()
            return False

        if event.is_mouse_down(1) and pos is not None:
            if btn_rect.collidepoint(pos) or field_rect.collidepoint(pos):
                if self._open:
                    self.close(app)
                    return True
                if (
                    self._popup_dismiss_pos is not None
                    and tuple(pos) == self._popup_dismiss_pos
                ):
                    # The outside-click routing already dismissed the popup
                    # for this very click (the field sits outside the popup
                    # rect). Consume it so the toggle does not immediately
                    # reopen the popup.
                    self._popup_dismiss_pos = None
                    return True
                self.open(app)
                return True
            return False

        if event.kind == EventType.KEY_DOWN and self._focused:
            if event.key == pygame.K_ESCAPE and self._open:
                self.close(app)
                return True
            if event.key == pygame.K_RETURN and not self._open:
                self.open(app)
                return True

        return False

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        r = self.rect
        fonts = theme.fonts
        font_size = fonts.scaled_size(_FONT_SCALE)
        field_h, btn_w = self._field_dims(fonts)
        field_w = r.width - btn_w
        # Chrome metrics are design pixels (PD-25): hairlines, the focus ring,
        # the text inset and the calendar-icon glyph resolve through the draw
        # ratio so they scale with the display. Identity stays raw/byte-exact.
        ratio = draw_ratio(theme)
        hairline = max(1, round(1 * ratio))
        ring = max(1, round(2 * ratio))
        text_inset = round(6 * ratio)

        # Field background
        field_rect = Rect(r.left, r.top, field_w, field_h)
        if not self.enabled:
            bg = theme.dark
        elif self._focused:
            bg = theme.light
        else:
            bg = theme.medium
        pygame.draw.rect(surface, bg, field_rect)
        border_color = theme.highlight if self._focused else theme.dark
        pygame.draw.rect(surface, border_color, field_rect, hairline)

        # Focus ring
        if self._focused:
            full = Rect(r.left, r.top, r.width, field_h)
            pygame.draw.rect(surface, theme.highlight, full, ring)

        # Value text
        val_color = theme.dark if not self.enabled else theme.text
        font = theme.fonts.font_instance(self._font_role, size=font_size)
        val_surf = self._get_cached_text_surface(font, self._value.isoformat(), val_color)
        ty = field_rect.top + (field_h - val_surf.get_height()) // 2
        surface.blit(val_surf, (field_rect.left + text_inset, ty))

        # Calendar icon button
        btn_rect = Rect(r.right - btn_w, r.top, btn_w, field_h)
        btn_bg = theme.dark if not self.enabled else (theme.light if self._btn_hovered else theme.medium)
        pygame.draw.rect(surface, btn_bg, btn_rect)
        pygame.draw.rect(surface, theme.dark, btn_rect, hairline)
        # Tiny calendar icon — the 12×10 design box and its tab/divider offsets
        # resolve from the draw ratio; centering keeps the identity formula.
        icon_w = max(1, round(12 * ratio))
        icon_h = max(1, round(10 * ratio))
        tab_up = max(1, round(2 * ratio))
        tab_down = max(1, round(1 * ratio))
        ic_x = btn_rect.left + btn_rect.width // 2 - icon_w // 2
        ic_y = btn_rect.top + btn_rect.height // 2 - (icon_h + tab_up) // 2
        ico_color = theme.dark if not self.enabled else theme.text
        pygame.draw.rect(surface, ico_color, Rect(ic_x, ic_y, icon_w, icon_h), hairline)
        tab1_x = ic_x + round(3 * ratio)
        tab2_x = ic_x + round(8 * ratio)
        pygame.draw.line(
            surface, ico_color, (tab1_x, ic_y - tab_up), (tab1_x, ic_y + tab_down), width=hairline
        )
        pygame.draw.line(
            surface, ico_color, (tab2_x, ic_y - tab_up), (tab2_x, ic_y + tab_down), width=hairline
        )
        div_y = ic_y + round(4 * ratio)
        pygame.draw.line(
            surface, ico_color, (ic_x, div_y), (ic_x + round(11 * ratio), div_y), width=hairline
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _clamp(self, d: date) -> date:
        if self._min_date and d < self._min_date:
            return self._min_date
        if self._max_date and d > self._max_date:
            return self._max_date
        return d

    def _field_dims(self, fonts: FontManager | None) -> tuple:
        """Return (field_h, btn_w) from font metrics."""
        if fonts is None:
            return 30, 28
        field_h = max(20, fonts.scaled_size(_FIELD_H_RATIO))
        btn_w = max(20, fonts.scaled_size(_BTN_W_RATIO))
        return field_h, btn_w

    def _get_cached_text_surface(self, font: _FontInstance, text: str, color: tuple[int, int, int]) -> pygame.Surface:
        cache_key = (self._font_role, font.point_size, text, color)
        cached = self._text_cache.get(cache_key)
        if cached is not None:
            self._text_cache.move_to_end(cache_key)
            return cached
        rendered = font.render(text, True, color)
        self._text_cache[cache_key] = rendered
        if len(self._text_cache) > _TEXT_CACHE_LIMIT:
            self._text_cache.popitem(last=False)
        return rendered
