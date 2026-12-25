"""DatePicker popup contract — top-most overlay, opaque panel, dismiss semantics.

The popup must (1) register through the OverlayManager so it paints above the
whole scene graph on an opaque panel (nothing that sat where the popup appears
remains visible under its contents), (2) stay active until either a click
outside the popup or a selection inside it dismisses it — a click inside the
popup may dismiss it (selection) or modify it (month navigation) — and
(3) resolve its geometry from the display theme so paint and hit agree at any
resolution.
"""
from __future__ import annotations

import unittest
from datetime import date

import pygame
from pygame import Rect

from gui_do.controls.input import date_picker_control as dpc
from gui_do.controls.input.date_picker_control import DatePickerControl
from gui_do.events.gui_event import EventType, GuiEvent
from gui_do.overlays.overlay_manager import OverlayManager

from tests import scaling_probe as probe

_OVERLAY_ID = dpc._OVERLAY_ID_PREFIX + "dp"


class _PointerState:
    def __init__(self) -> None:
        self.pointer_pos = (0, 0)


class PopupHostApp:
    """Minimal host wiring a real OverlayManager.

    The popup contract needs the manager's route/draw behaviour (inside-click
    routing, outside-click dismissal, top-most draw), not a recording stub.
    ``input_state.pointer_pos`` mirrors the application pipeline, which sets
    the logical pointer position before routing pointer events.
    """

    def __init__(self, theme_) -> None:
        self.theme = theme_
        self.overlay = OverlayManager()
        self.input_state = _PointerState()


def _key_event(key: int) -> GuiEvent:
    return GuiEvent(kind=EventType.KEY_DOWN, type=pygame.KEYDOWN, key=key, mod=0)


class TestDatePickerPopupContract(unittest.TestCase):
    def setUp(self) -> None:
        probe.ensure_display()

    def _picker(self, theme_=None, on_change=None):
        theme_ = theme_ if theme_ is not None else probe.theme()
        app = PopupHostApp(theme_)
        picker = DatePickerControl(
            "dp", Rect(40, 40, 180, 30), value=date(2026, 1, 15), on_change=on_change
        )
        return app, picker, theme_

    def _open_popup(self, app: PopupHostApp, picker: DatePickerControl, theme_):
        """Click the field; return the popup panel that should now be registered."""
        pressed = picker.handle_event(
            probe.event(EventType.MOUSE_BUTTON_DOWN, (50, 55)), app, theme_
        )
        self.assertTrue(pressed)
        self.assertTrue(picker.is_open)
        self.assertTrue(app.overlay.has_overlay(_OVERLAY_ID))
        rec = app.overlay._record_by_owner[_OVERLAY_ID]
        return rec.control

    def _panel_rect(self, app: PopupHostApp) -> Rect:
        rec = app.overlay._record_by_owner[_OVERLAY_ID]
        return Rect(rec.control.rect)

    def _day_cell_center(self, panel, theme_, row: int, col: int) -> tuple[int, int]:
        header_h, day_lbl_h, cell_w, cell_h, _font_size = dpc._calendar_dims(theme_.fonts)
        x = panel.rect.left + col * cell_w + cell_w // 2
        y = panel.rect.top + header_h + day_lbl_h + row * cell_h + cell_h // 2
        return (x, y)

    # ------------------------------------------------------------------
    # Registration / top-most draw / opaque panel
    # ------------------------------------------------------------------

    def test_field_click_registers_top_most_overlay(self):
        app, picker, theme_ = self._picker()
        panel = self._open_popup(app, picker, theme_)
        # Identity geometry: 7 columns of resolved cells + header + day labels.
        self.assertEqual((panel.rect.width, panel.rect.height), (168, 165))
        picker.close(app)
        self.assertFalse(app.overlay.has_overlay(_OVERLAY_ID))
        self.assertFalse(picker.is_open)

    def test_popup_paints_over_scene_on_an_opaque_panel(self):
        app, picker, theme_ = self._picker()
        panel = self._open_popup(app, picker, theme_)
        panel_rect = Rect(panel.rect)

        surface = pygame.Surface((800, 600), pygame.SRCALPHA)
        sibling_color = (255, 0, 0, 255)
        # Whatever sits where the popup appears must not remain visible under it.
        pygame.draw.rect(surface, sibling_color, panel_rect)
        picker.draw(surface, theme_)
        app.overlay.draw(surface, app.theme)

        # Probe the empty last week row, 2px inside the border — pure panel
        # background, clear of glyphs and the corner-radius zone.
        probe_pos = (panel_rect.left + 2, panel_rect.bottom - 2)
        pixel = surface.get_at(probe_pos)
        self.assertNotEqual(tuple(pixel[:3]), sibling_color[:3])
        self.assertEqual(pixel[3], 255)
        self.assertEqual(tuple(pixel[:3]), tuple(theme_.background)[:3])

    # ------------------------------------------------------------------
    # Dismiss semantics
    # ------------------------------------------------------------------

    def test_outside_click_dismisses_popup(self):
        app, picker, theme_ = self._picker()
        self._open_popup(app, picker, theme_)
        app.input_state.pointer_pos = (600, 550)
        consumed = app.overlay.route_event(
            probe.event(EventType.MOUSE_BUTTON_DOWN, (600, 550)), app
        )
        # Dismissal does not consume — the scene may still handle the click.
        self.assertFalse(consumed)
        self.assertFalse(app.overlay.has_overlay(_OVERLAY_ID))
        self.assertFalse(picker.is_open)

    def test_field_click_while_open_dismisses_without_reopen(self):
        app, picker, theme_ = self._picker()
        self._open_popup(app, picker, theme_)
        # Pipeline order: the outside-click routing dismisses the popup
        # (the field sits outside the popup rect) before scene dispatch.
        app.input_state.pointer_pos = (50, 55)
        app.overlay.route_event(probe.event(EventType.MOUSE_BUTTON_DOWN, (50, 55)), app)
        self.assertFalse(app.overlay.has_overlay(_OVERLAY_ID))
        # Scene dispatch then reaches the picker with the same click: it must
        # consume it so the toggle does not immediately reopen the popup.
        again = picker.handle_event(
            probe.event(EventType.MOUSE_BUTTON_DOWN, (50, 55)), app, theme_
        )
        self.assertTrue(again)
        self.assertFalse(app.overlay.has_overlay(_OVERLAY_ID))
        self.assertFalse(picker.is_open)

    def test_field_toggle_closes_when_no_dismissal_precedes(self):
        app, picker, theme_ = self._picker()
        self._open_popup(app, picker, theme_)
        # Direct dispatch without outside-click routing: the toggle closes.
        picker.handle_event(probe.event(EventType.MOUSE_BUTTON_DOWN, (50, 55)), app, theme_)
        self.assertFalse(app.overlay.has_overlay(_OVERLAY_ID))
        self.assertFalse(picker.is_open)

    def test_day_selection_changes_value_and_dismisses(self):
        seen: list[date] = []
        app, picker, theme_ = self._picker(on_change=lambda d: seen.append(d))
        panel = self._open_popup(app, picker, theme_)
        # January 2026, week 2 / col 4 is day 16.
        pos = self._day_cell_center(panel, theme_, 2, 4)
        app.input_state.pointer_pos = pos
        consumed = app.overlay.route_event(
            probe.event(EventType.MOUSE_BUTTON_DOWN, pos), app
        )
        self.assertTrue(consumed)
        self.assertEqual(picker.value, date(2026, 1, 16))
        self.assertEqual(seen, [date(2026, 1, 16)])
        self.assertFalse(app.overlay.has_overlay(_OVERLAY_ID))
        self.assertFalse(picker.is_open)

    def test_nav_click_modifies_month_and_keeps_popup_open(self):
        app, picker, theme_ = self._picker()
        panel = self._open_popup(app, picker, theme_)
        cal = panel.children[0]
        header_h, _day_lbl_h, _cell_w, _cell_h, font_size = dpc._calendar_dims(theme_.fonts)
        nav_w = max(16, round(font_size * dpc._CAL_NAV_BTN_W_RATIO))
        pos = (panel.rect.left + nav_w // 2, panel.rect.top + header_h // 2)
        app.input_state.pointer_pos = pos
        consumed = app.overlay.route_event(probe.event(EventType.MOUSE_BUTTON_DOWN, pos), app)
        self.assertTrue(consumed)
        self.assertEqual((cal._nav_year, cal._nav_month), (2025, 12))
        # Modification keeps the popup active.
        self.assertTrue(app.overlay.has_overlay(_OVERLAY_ID))
        self.assertTrue(picker.is_open)

    def test_escape_dismisses_popup(self):
        app, picker, theme_ = self._picker()
        self._open_popup(app, picker, theme_)
        consumed = app.overlay.route_event(_key_event(pygame.K_ESCAPE), app)
        self.assertTrue(consumed)
        self.assertFalse(app.overlay.has_overlay(_OVERLAY_ID))
        self.assertFalse(picker.is_open)

    def test_reopen_resets_navigation_to_value_month(self):
        app, picker, theme_ = self._picker()
        panel = self._open_popup(app, picker, theme_)
        cal = panel.children[0]
        header_h, _day_lbl_h, _cell_w, _cell_h, font_size = dpc._calendar_dims(theme_.fonts)
        nav_w = max(16, round(font_size * dpc._CAL_NAV_BTN_W_RATIO))
        pos = (panel.rect.left + nav_w // 2, panel.rect.top + header_h // 2)
        app.input_state.pointer_pos = pos
        app.overlay.route_event(probe.event(EventType.MOUSE_BUTTON_DOWN, pos), app)
        self.assertEqual((cal._nav_year, cal._nav_month), (2025, 12))
        picker.close(app)
        self.assertFalse(app.overlay.has_overlay(_OVERLAY_ID))
        panel2 = self._open_popup(app, picker, theme_)
        cal2 = panel2.children[0]
        self.assertEqual((cal2._nav_year, cal2._nav_month), (2026, 1))

    # ------------------------------------------------------------------
    # Resolution independence
    # ------------------------------------------------------------------

    def test_popup_geometry_and_day_hit_scale_with_display(self):
        theme_ = probe.scaled_theme(2.0)
        app, picker, theme_ = self._picker(theme_)
        panel = self._open_popup(app, picker, theme_)
        # font 28 → cell 49×42, header 42, day labels 35 → 343×329.
        self.assertEqual((panel.rect.width, panel.rect.height), (343, 329))
        # The day hit path resolves from the same scaled theme the draw uses.
        pos = self._day_cell_center(panel, theme_, 2, 4)
        app.input_state.pointer_pos = pos
        consumed = app.overlay.route_event(probe.event(EventType.MOUSE_BUTTON_DOWN, pos), app)
        self.assertTrue(consumed)
        self.assertEqual(picker.value, date(2026, 1, 16))
        self.assertFalse(app.overlay.has_overlay(_OVERLAY_ID))


class TestDatePickerChromeAtDisplayScale(unittest.TestCase):
    """PD-25: the field hairlines, focus ring, text inset and the calendar icon
    are design chrome — they must scale with the display, and identity stays
    byte-identical to the raw design values."""

    def setUp(self) -> None:
        probe.ensure_display()

    def _draw(self, theme_, rect: Rect):
        picker = DatePickerControl("dp", rect, value=date(2026, 1, 15))
        surface = pygame.Surface((rect.right + 40, rect.bottom + 40), pygame.SRCALPHA)
        picker.draw(surface, theme_)
        return picker, surface

    def _btn_rect(self, picker: DatePickerControl, theme_) -> Rect:
        field_h, btn_w = picker._field_dims(theme_.fonts)
        r = picker.rect
        return Rect(r.right - btn_w, r.top, btn_w, field_h)

    def _icon_bbox(self, surface, theme_, btn_rect: Rect) -> tuple[int, int, int, int]:
        """(x, width, y, height) of the icon pixels (theme.text) in the button."""
        color = tuple(theme_.text)[:3]
        xs: list[int] = []
        ys: list[int] = []
        for y in range(btn_rect.top, btn_rect.bottom):
            for x in range(btn_rect.left, btn_rect.right):
                if tuple(surface.get_at((x, y))[:3]) == color:
                    xs.append(x)
                    ys.append(y)
        self.assertTrue(xs, "icon not painted")
        return (min(xs), max(xs) - min(xs) + 1, min(ys), max(ys) - min(ys) + 1)

    def _border_thickness(self, surface, theme_, picker: DatePickerControl) -> int:
        """Dark pixels in a column crossing the field's top border."""
        field_h, btn_w = picker._field_dims(theme_.fonts)
        r = picker.rect
        field_rect = Rect(r.left, r.top, r.width - btn_w, field_h)
        dark = tuple(theme_.dark)[:3]
        return sum(
            1
            for y in range(field_rect.top, field_rect.top + 8)
            if tuple(surface.get_at((field_rect.left + 5, y))[:3]) == dark
        )

    def test_icon_and_border_hairline_scale_with_display(self):
        id_theme = probe.theme()
        picker_id, surf_id = self._draw(id_theme, Rect(40, 40, 180, 30))
        btn_id = self._btn_rect(picker_id, id_theme)
        _, w_id, _, h_id = self._icon_bbox(surf_id, id_theme, btn_id)
        border_id = self._border_thickness(surf_id, id_theme, picker_id)
        # Identity chrome stays the raw design values.
        self.assertEqual((w_id, h_id), (12, 12))
        self.assertEqual(border_id, 1)

        theme_ = probe.scaled_theme(2.0)
        picker_2, surf_2 = self._draw(theme_, Rect(40, 40, 180, 64))
        btn_2 = self._btn_rect(picker_2, theme_)
        _, w_2, _, h_2 = self._icon_bbox(surf_2, theme_, btn_2)
        border_2 = self._border_thickness(surf_2, theme_, picker_2)

        self.assertEqual(w_2, 2 * w_id)
        self.assertEqual(h_2, 2 * h_id)
        self.assertEqual(border_2, 2 * border_id)


if __name__ == "__main__":
    unittest.main()
