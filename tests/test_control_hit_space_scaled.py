"""Hit-testing space for controls that laid out interactive sub-rects in ``draw``.

A render-zoomed window re-places its whole subtree, draws, then restores every rect.
Any control that cached its hit rects *during* that draw held canvas-space geometry,
while the window hands children event positions mapped into window space — so on a
scaled window its buttons, crumbs and chip close buttons were unclickable.

Pins the fix (PD-6/PD-7, BC-5): controls derive item geometry on demand for the space
the event arrives in, and ``*_layout()`` with no theme means window (design) space.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.controls.chrome.toolbar_control import ToolbarControl, ToolbarItem
from gui_do.controls.display.breadcrumb_control import BreadcrumbControl, BreadcrumbItem
from gui_do.controls.input.chip_input_control import ChipInputControl
from gui_do.events.gui_event import EventType, GuiEvent
from gui_do.graphics.built_in_factory import BuiltInGraphicsFactory
from gui_do.theme.color_theme import ColorTheme
from gui_do.theme.design_metrics import measure_text_width

pygame.init()
pygame.display.set_mode((1, 1))

ZOOM = 0.5


def _theme() -> ColorTheme:
    theme = ColorTheme()
    theme.register_font_role("body", size=16)
    theme.graphics_factory = BuiltInGraphicsFactory(theme, scale=1.0)
    return theme


def _zoomed_draw(control, zoom: float = ZOOM) -> None:
    """Draw as the window's render-zoom path does: re-place, draw, restore."""
    original = Rect(control.rect)
    control.rect = Rect(
        round(original.x * zoom),
        round(original.y * zoom),
        max(1, round(original.width * zoom)),
        max(1, round(original.height * zoom)),
    )
    control.draw(pygame.Surface((control.rect.width, control.rect.height)), _theme().scaled(zoom))
    control.rect = original


def _click(control, point: tuple[int, int], theme=None) -> bool:
    event = GuiEvent(kind=EventType.MOUSE_BUTTON_DOWN, type=0, pos=point, button=1)
    return control.handle_event(event, app=None, theme=theme)


class TestMeasureTextWidth(unittest.TestCase):
    def test_uses_font_measurement_when_available(self):
        class _Font:
            @staticmethod
            def text_size(text: str):
                return (len(text) * 7, 12)

        self.assertEqual(21, measure_text_width(_Font(), "abc", 16))

    def test_falls_back_to_size_estimate_without_a_font(self):
        self.assertEqual(6 * 8, measure_text_width(None, "abcdef", 16))

    def test_missing_text_size_falls_back(self):
        self.assertEqual(4 * 8, measure_text_width(object(), "abcd", 16))


class TestToolbarHitSpace(unittest.TestCase):
    def _bar(self) -> tuple[ToolbarControl, list[str]]:
        fired: list[str] = []
        bar = ToolbarControl(
            "tb",
            Rect(0, 100, 30 + 400, 30),
            items=[
                ToolbarItem("New", on_click=lambda: fired.append("new")),
                ToolbarItem("Open", on_click=lambda: fired.append("open")),
                ToolbarItem(separator=True),
                ToolbarItem("Run", on_click=lambda: fired.append("run")),
            ],
        )
        bar.rect = Rect(0, 100, 400, 30)
        return bar, fired

    def test_button_click_after_a_scaled_draw_fires(self):
        bar, fired = self._bar()
        _zoomed_draw(bar)
        items = bar._item_layout(_theme())
        target = items[1].rect
        assert target is not None

        self.assertTrue(_click(bar, target.center, theme=_theme()))
        self.assertTrue(_click_up(bar, target.center, theme=_theme()))
        self.assertEqual(["open"], fired)

    def test_separator_is_not_a_target(self):
        bar, fired = self._bar()
        _zoomed_draw(bar)
        separator = bar._item_layout(_theme())[2]
        self.assertIsNone(separator.rect)
        self.assertFalse(_click(bar, (separator.sep_x, bar.rect.top + 5), theme=_theme()))
        self.assertEqual([], fired)

    def test_layout_without_a_theme_stays_in_window_space(self):
        bar, _fired = self._bar()
        _zoomed_draw(bar)
        design = bar._item_layout(_theme())[0].rect
        drawn = bar._hit_rects[0]
        plain = bar._item_layout()[0].rect
        assert design is not None and drawn is not None and plain is not None
        # The theme-less layout is a design-space estimate, not the halved draw layout.
        self.assertLess(abs(plain.width - design.width), 0.25 * design.width)
        self.assertGreater(plain.width, 1.5 * drawn.width)


def _click_up(control, point: tuple[int, int], theme=None) -> bool:
    event = GuiEvent(kind=EventType.MOUSE_BUTTON_UP, type=0, pos=point, button=1)
    return control.handle_event(event, app=None, theme=theme)


class TestBreadcrumbHitSpace(unittest.TestCase):
    def _crumbs(self) -> tuple[BreadcrumbControl, list[str]]:
        fired: list[str] = []
        crumb = BreadcrumbControl(
            "bc",
            Rect(0, 40, 400, 24),
            items=[
                BreadcrumbItem("Home", on_click=lambda item: fired.append(item.label)),
                BreadcrumbItem("Projects", on_click=lambda item: fired.append(item.label)),
                BreadcrumbItem("gui_do"),
            ],
        )
        return crumb, fired

    def test_crumb_click_after_a_scaled_draw_navigates(self):
        crumb, fired = self._crumbs()
        _zoomed_draw(crumb)
        segments = crumb._segment_layout(_theme())
        self.assertTrue(_click(crumb, segments[0].label_rect.center, theme=_theme()))
        self.assertEqual(["Home"], fired)

    def test_last_segment_is_not_clickable(self):
        crumb, fired = self._crumbs()
        _zoomed_draw(crumb)
        segments = crumb._segment_layout(_theme())
        self.assertFalse(segments[-1].clickable)
        self.assertFalse(_click(crumb, segments[-1].label_rect.center, theme=_theme()))
        self.assertEqual([], fired)

    def test_canvas_space_point_does_not_navigate(self):
        crumb, fired = self._crumbs()
        _zoomed_draw(crumb)
        segments = crumb._segment_layout(_theme())
        # Drawn geometry lives at half scale; the design-space second crumb does not
        # sit where its drawn counterpart was painted.
        drawn_second_centre = (segments[1].label_rect.centerx // 2, 40)
        _click(crumb, drawn_second_centre, theme=_theme())
        self.assertNotEqual(["Projects"], fired)


class TestChipCloseHitSpace(unittest.TestCase):
    def _chips(self) -> ChipInputControl:
        control = ChipInputControl("chips", Rect(0, 0, 300, 36), values=["python", "pygame"])
        return control

    def test_close_button_click_after_a_scaled_draw_removes_the_chip(self):
        control = self._chips()
        _zoomed_draw(control)
        close_rects = control._close_layout(_theme())
        self.assertEqual(2, len(close_rects))
        target = close_rects[1]
        assert close_rects[1] is not None
        target = close_rects[1]

        self.assertTrue(_click(control, target.center, theme=_theme()))
        self.assertEqual(["python"], control.values)

    def test_disabled_control_exposes_no_close_targets(self):
        control = self._chips()
        control.enabled = False
        _zoomed_draw(control)
        self.assertEqual([None, None], control._close_layout(_theme()))

    def test_close_layout_without_a_theme_stays_in_window_space(self):
        control = self._chips()
        _zoomed_draw(control)
        design = control._close_layout(_theme())[0]
        drawn = control._chip_close_rects[0]
        plain = control._close_layout()[0]
        assert drawn is not None and plain is not None
        # The theme-less path is a design-space *estimate*: same space, not exact
        # metrics (event dispatch in the app always supplies the app theme).
        self.assertNotEqual(tuple(plain), tuple(drawn))
        self.assertLess(abs(plain.height - design.height), 12)


if __name__ == "__main__":
    unittest.main()
