"""The data-bound tab inside a render-zoomed window (stage 7).

Virtualized lists, a tab strip and a canvas are hosted and driven at ratios below 1:
row metrics must resolve with the draw, thumbs must latch where painted, and the
canvas must present its logical buffer at the drawn rect while keeping its own pixel
space.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from features.controls_demo.controls_demo_data_page import DataBoundPage
from gui_do import CanvasControl, DataGridControl, ListViewControl, TabControl, TreeControl
from gui_do.events.gui_event import EventType
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))

PAGE_RECT = Rect(0, 0, 1536, 822)
ZOOMS = (1.0, 0.5, 0.35)


def _page() -> DataBoundPage:
    return DataBoundPage(PAGE_RECT, caption="Data-Bound")


def _windowed_page(zoom: float) -> tuple[object, DataBoundPage]:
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


def _press(window, control, screen_point, zoom: float, theme, app=None) -> bool:
    point = probe.window_point_for(window, screen_point, zoom)
    event = probe.event(
        EventType.MOUSE_BUTTON_DOWN, point,
        view_zoom=zoom, view_origin=(window.rect.x, window.rect.y),
    )
    return bool(control.handle_event(event, app, theme))


class TestDataPageHosting(unittest.TestCase):
    def test_page_hosts_every_data_control(self):
        page = _page()
        kinds = {type(control) for control in page.controls()}
        for expected in (DataGridControl, ListViewControl, TreeControl, TabControl, CanvasControl):
            self.assertIn(expected, kinds, f"{expected.__name__} missing from the page")

    def test_every_control_sits_inside_the_page(self):
        for rect_size in ((1536, 822), (1536, 500), (800, 558)):
            page = DataBoundPage(Rect(0, 0, *rect_size), caption="Data-Bound")
            page_area = page.panel.rect
            for control in page.controls():
                self.assertTrue(
                    page_area.contains(control.rect),
                    f"{control.control_id} {tuple(control.rect)} escapes page {tuple(page_area)}",
                )
                for caption in page.captions():
                    self.assertTrue(page_area.contains(caption.rect))


class TestDataPageAtZoom(unittest.TestCase):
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

    def test_canvas_presents_at_the_drawn_rect_but_keeps_its_logical_size(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            canvas = page.canvas
            _surface, band = _draw_and_locate(window, canvas, theme)
            logical = canvas.logical_size
            self.assertGreater(logical[0], 1, "the canvas must keep a real logical width")
            self.assertLessEqual(
                abs(band.width - round(logical[0] * zoom)), 2,
                f"canvas drawn {band.width} wide for a {logical[0]} logical width at zoom {zoom}",
            )

    def test_canvas_frames_change_while_zoomed(self):
        zoom = 0.5
        theme = probe.theme()
        window, page = _windowed_page(zoom)
        frames = []
        for _ in range(3):
            page.update(1 / 30)
            surface, band = _draw_and_locate(window, page.canvas, theme)
            frames.append(pygame.image.tobytes(surface.subsurface(band).copy(), "RGB"))
        self.assertGreater(len(set(frames)), 1, "the canvas froze while the window was scaled")


class TestDataPressBeforeFirstDraw(unittest.TestCase):
    """A press that arrives before the control ever drew must not raise.

    The painted-thumb geometry is recorded during drawing; reading it uninitialised
    crashed the application when a tab was clicked before its page was drawn.
    """

    def test_press_without_a_prior_draw_is_safe(self):
        page = _page()
        for control in (page.data_grid, page.list_view, page.tree):
            event = probe.event(EventType.MOUSE_BUTTON_DOWN, (control.rect.left + 4, control.rect.top + 4))
            handled = control.handle_event(event, probe.StubApp(), probe.theme())
            self.assertIsInstance(handled, bool, f"{control.control_id} raised on a first press")

    def test_shared_base_initialises_the_painted_state(self):
        from gui_do.controls.base._virtualized_scroll_list_base import _VirtualizedScrollListBase

        page = _page()
        for control in (page.data_grid, page.list_view, page.tree):
            self.assertIsInstance(control, _VirtualizedScrollListBase)
            self.assertIsNone(control._drawn_handle)
            self.assertEqual(1.0, control._drawn_zoom)


class TestDataInteractionsAtZoom(unittest.TestCase):
    def test_tab_strip_selects_at_zoom(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            tabs = page.tabs
            _draw_and_locate(window, tabs, theme)
            second = Rect(tabs._tab_rects[1])
            screen = (
                window.display_rect.left + second.centerx,
                window.display_rect.top + second.centery,
            )
            self.assertTrue(_press(window, tabs, screen, zoom, theme), f"zoom {zoom}")
            self.assertIn("tab details", page.status.text, f"zoom {zoom}")

    def test_list_thumb_drags_at_zoom(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            view = page.list_view
            _surface, _rect = _draw_and_locate(window, view, theme)
            thumb = view._drawn_handle
            self.assertIsNotNone(thumb, f"no painted thumb at zoom {zoom}")
            screen = (
                window.display_rect.left + thumb.centerx,
                window.display_rect.top + thumb.centery,
            )
            app = probe.StubApp()
            self.assertTrue(_press(window, view, screen, zoom, theme, app=app), f"zoom {zoom}")
            before = view.scroll_offset
            app.logical_pointer_pos = (screen[0], screen[1] + 30)
            view.handle_event(
                probe.event(EventType.MOUSE_MOTION, (0, 0), view_zoom=zoom, view_origin=(window.rect.x, window.rect.y)),
                app,
                theme,
            )
            self.assertGreater(view.scroll_offset, before, f"the list did not scroll at zoom {zoom}")


if __name__ == "__main__":
    unittest.main()
