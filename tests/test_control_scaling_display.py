"""The display tab inside a render-zoomed window (stage 4).

Every display-tier control is hosted on the demo's display page and driven at
ratios below 1: the page must contain its controls at any window size, drawing must
not raise, text must track the zoom, and animated content must keep advancing while
the window is scaled.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from features.controls_demo.controls_demo_display_page import DisplayPage
from gui_do.events.gui_event import EventType
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))

PAGE_RECT = Rect(0, 0, 1536, 822)
ZOOMS = (1.0, 0.5, 0.35)


def _page() -> DisplayPage:
    return DisplayPage(PAGE_RECT, caption="Display")


def _windowed_page(zoom: float) -> tuple[object, DisplayPage]:
    page = _page()
    window = probe.make_window(zoom, size=(1536, 900))
    window.add_child(page.panel)
    page.panel.set_rect(
        Rect(window.rect.left + 20, window.rect.top + 30, PAGE_RECT.width, PAGE_RECT.height)
    )
    page.layout(page.panel.rect)
    probe.draw(window, probe.theme())
    return window, page


def _drawn_rect(page_control, window, theme) -> Rect:
    """The rect *page_control* used during the last draw (canvas space)."""
    box: dict[str, Rect] = {}
    original = page_control.draw

    def recording(surface, theme_):
        box["rect"] = Rect(page_control.rect)
        original(surface, theme_)

    page_control.draw = recording
    try:
        probe.draw(window, theme)
    finally:
        page_control.draw = original
    return box["rect"]


def _draw_and_locate(window, control, theme) -> tuple[pygame.Surface, Rect]:
    """Draw once and return (surface, the control's painted rect on screen)."""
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
    # Screen space: the harness surface is screen-sized and the window draws at its
    # display position, so a canvas rect has to carry that offset.
    drawn = box["rect"]
    band = Rect(
        window.display_rect.left + drawn.left,
        window.display_rect.top + drawn.top,
        drawn.width,
        drawn.height,
    )
    return surface, band


def _press_at(window, drawn: Rect, zoom: float, control, theme, app=None) -> bool:
    screen = probe.screen_point_for(window, drawn, zoom)
    point = probe.window_point_for(window, screen, zoom)
    stamped = probe.event(
        EventType.MOUSE_BUTTON_DOWN, point, view_zoom=window.zoom, view_origin=(window.rect.x, window.rect.y)
    )
    return bool(control.handle_event(stamped, app, theme))


class TestDisplayPageHosting(unittest.TestCase):
    def test_page_hosts_every_display_control(self):
        page = _page()
        ids = sorted(control.control_id for control in page.controls())
        expected = [
            "demo_display_animated_image",
            "demo_display_arrow_box",
            "demo_display_breadcrumb",
            "demo_display_frame",
            "demo_display_image",
            "demo_display_indeterminate_bar",
            "demo_display_label",
            "demo_display_progress_bar",
            "demo_display_rich_label",
        ]
        self.assertEqual(expected, ids)

    def test_every_control_sits_inside_the_page(self):
        for rect_size in ((1536, 822), (1536, 500), (800, 558)):
            page = DisplayPage(Rect(0, 0, *rect_size), caption="Display")
            page_area = page.panel.rect
            for control in page.controls():
                self.assertTrue(
                    page_area.contains(control.rect),
                    f"{control.control_id} {tuple(control.rect)} escapes page {tuple(page_area)}",
                )
                for caption in page.captions():
                    self.assertTrue(page_area.contains(caption.rect))


class TestDisplayPageAtZoom(unittest.TestCase):
    def test_every_zoom_draws_without_raising(self):
        for zoom in ZOOMS:
            window, _page = _windowed_page(zoom)
            surface = probe.draw(window, probe.theme())
            self.assertGreater(probe.painted_pixels(surface), 0, f"nothing painted at zoom {zoom}")

    def test_label_text_shrinks_with_the_zoom(self):
        theme = probe.theme()
        base = _page()
        base.panel.draw(pygame.Surface((1536, 822), pygame.SRCALPHA), theme)
        base_width = base.label._rendered_surface.get_width()
        for zoom in (0.5, 0.35):
            scaled = _page()
            scaled.panel.draw(pygame.Surface((1536, 822), pygame.SRCALPHA), theme.scaled(zoom))
            width = scaled.label._rendered_surface.get_width()
            self.assertLessEqual(
                abs(width / base_width - zoom), 0.15,
                f"label text ratio {width / base_width:.2f} at zoom {zoom}",
            )

    def test_image_is_presented_at_the_drawn_rect(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            drawn = _drawn_rect(page.image, window, theme)
            presented = page.image._scaled_size or page.image._base_image.get_size()
            self.assertLessEqual(
                abs(presented[0] - drawn.width), 1,
                f"image presented {presented[0]}px wide inside a {drawn.width}px rect at zoom {zoom}",
            )

    def test_animated_image_keeps_advancing_while_zoomed(self):
        zoom = 0.5
        theme = probe.theme()
        window, page = _windowed_page(zoom)
        frames = []
        for _ in range(3):
            page.update(1.0 / 4.0)
            surface, band = _draw_and_locate(window, page.animated_image, theme)
            frames.append(pygame.image.tobytes(surface.subsurface(band).copy(), "RGB"))
        self.assertGreater(len(set(frames)), 1, f"the animated image froze at zoom {zoom}")

    def test_progress_bar_and_frame_fill_their_rects(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            for control in (page.progress_bar, page.frame):
                surface, band = _draw_and_locate(window, control, theme)
                self.assertGreater(
                    probe.painted_pixels(surface, band), 0, f"{control.control_id} not painted"
                )


class TestDisplayInteractionsAtZoom(unittest.TestCase):
    def _press(self, window, control, screen_point, zoom, theme, app=None) -> bool:
        point = probe.window_point_for(window, screen_point, zoom)
        event = probe.event(
            EventType.MOUSE_BUTTON_DOWN, point,
            view_zoom=window.zoom, view_origin=(window.rect.x, window.rect.y),
        )
        return bool(control.handle_event(event, app, theme))

    def test_breadcrumb_click_reaches_the_control(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            crumb = page.breadcrumb
            _surface, _band = _draw_and_locate(window, crumb, theme)
            first = Rect(crumb._hit_rects[0])
            screen = (
                window.display_rect.left + first.centerx,
                window.display_rect.top + first.centery,
            )
            self.assertTrue(self._press(window, crumb, screen, zoom, theme), f"zoom {zoom}")
            self.assertIn("breadcrumb", page.status.text, f"zoom {zoom}")

    def test_arrow_box_click_reaches_the_control(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            box = page.arrow_box
            _surface, band = _draw_and_locate(window, box, theme)
            app = probe.StubApp()
            self.assertTrue(self._press(window, box, band.center, zoom, theme, app=app), f"zoom {zoom}")
            self.assertIn("arrow box", page.status.text, f"zoom {zoom}")


if __name__ == "__main__":
    unittest.main()
