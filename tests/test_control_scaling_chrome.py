"""The chrome tab inside a render-zoomed window (stage 5).

Chrome controls are written for window/scene chrome, so each one is hosted and then
*probed*: build, draw at a ratio below 1, and route input where the control supports
it. What works and what degrades is recorded in the stage log rather than assumed.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from features.controls_demo.controls_demo_chrome_page import ChromePage
from gui_do.events.gui_event import EventType
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))

PAGE_RECT = Rect(0, 0, 1536, 822)
ZOOMS = (1.0, 0.5, 0.35)


def _page() -> ChromePage:
    return ChromePage(PAGE_RECT, caption="Chrome")


def _windowed_page(zoom: float) -> tuple[object, ChromePage]:
    page = _page()
    window = probe.make_window(zoom, size=(1536, 900))
    window.add_child(page.panel)
    page.panel.set_rect(
        Rect(window.rect.left + 20, window.rect.top + 30, PAGE_RECT.width, PAGE_RECT.height)
    )
    page.layout(page.panel.rect)
    probe.draw(window, probe.theme())
    return window, page


def _draw_and_locate(window, control, theme) -> tuple[pygame.Surface, Rect]:
    """Draw once and return (surface, the control's painted rect in screen space)."""
    box: dict[str, Rect] = {}
    original = control.draw

    def recording(surface, theme_):
        box["rect"] = Rect(control.rect)
        original(surface, theme_)

    control.draw = recording
    try:
        surface = probe.draw(window, theme)
    finally:
        control.draw = original
    drawn = box["rect"]
    band = Rect(
        window.display_rect.left + drawn.left,
        window.display_rect.top + drawn.top,
        drawn.width,
        drawn.height,
    )
    return surface, band


def _press(window, control, screen_point, zoom, theme, app=None) -> bool:
    point = probe.window_point_for(window, screen_point, zoom)
    event = probe.event(
        EventType.MOUSE_BUTTON_DOWN, point,
        view_zoom=window.zoom, view_origin=(window.rect.x, window.rect.y),
    )
    return bool(control.handle_event(event, app, theme))


class TestChromePageHosting(unittest.TestCase):
    def test_page_hosts_every_chrome_control(self):
        page = _page()
        ids = sorted(control.control_id for control in page.controls())
        expected = [
            "demo_chrome_inspector",
            "demo_chrome_menu_strip",
            "demo_chrome_notification_panel",
            "demo_chrome_status_bar",
            "demo_chrome_task_panel",
            "demo_chrome_toolbar",
        ]
        self.assertEqual(expected, ids)

    def test_every_control_sits_inside_the_page(self):
        for rect_size in ((1536, 822), (1536, 500), (800, 558)):
            page = ChromePage(Rect(0, 0, *rect_size), caption="Chrome")
            page_area = page.panel.rect
            for control in page.controls():
                self.assertTrue(
                    page_area.contains(control.rect),
                    f"{control.control_id} {tuple(control.rect)} escapes page {tuple(page_area)}",
                )
                for caption in page.captions():
                    self.assertTrue(page_area.contains(caption.rect))

    def test_every_control_gets_a_usable_rect(self):
        page = _page()
        for control in page.controls():
            self.assertGreater(control.rect.width, 8, f"{control.control_id} has no width")
            self.assertGreater(control.rect.height, 8, f"{control.control_id} has no height")


class TestChromePageAtZoom(unittest.TestCase):
    def test_every_zoom_draws_without_raising(self):
        for zoom in ZOOMS:
            window, _page = _windowed_page(zoom)
            surface = probe.draw(window, probe.theme())
            self.assertGreater(probe.painted_pixels(surface), 0, f"nothing painted at zoom {zoom}")

    def test_each_control_paints_its_own_band(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            for control in page.controls():
                surface, band = _draw_and_locate(window, control, theme)
                self.assertGreater(
                    probe.painted_pixels(surface, band), 0,
                    f"{control.control_id} painted nothing at zoom {zoom}",
                )

    def test_status_bar_tick_reaches_the_control(self):
        _window, page = _windowed_page(0.5)
        before = [slot.text for slot in page.status_bar._slots]
        page.update(1 / 60)
        page.update(1 / 60)
        after = [slot.text for slot in page.status_bar._slots]
        self.assertNotEqual(before, after, "the page tick never reached the status bar")


class TestChromeInteractionsAtZoom(unittest.TestCase):
    def test_toolbar_click_reaches_the_control(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            _surface, _band = _draw_and_locate(window, page.toolbar, theme)
            hit = Rect(page.toolbar._hit_rects[1])
            screen = (window.display_rect.left + hit.centerx, window.display_rect.top + hit.centery)
            point = probe.window_point_for(window, screen, zoom)
            stamp = {"view_zoom": window.zoom, "view_origin": (window.rect.x, window.rect.y)}
            self.assertTrue(
                page.toolbar.handle_event(
                    probe.event(EventType.MOUSE_BUTTON_DOWN, point, **stamp), None, theme
                ),
                f"zoom {zoom}",
            )
            page.toolbar.handle_event(
                probe.event(EventType.MOUSE_BUTTON_UP, point, **stamp), None, theme
            )
            self.assertIn("toolbar Open", page.status.text, f"zoom {zoom}")

    def test_task_panel_keeps_its_child_inside(self):
        page = _page()
        child = page.task_panel.children[0]
        self.assertTrue(page.task_panel.rect.contains(child.rect))


if __name__ == "__main__":
    unittest.main()
