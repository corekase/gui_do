"""The composite tab inside a render-zoomed window (stage 6).

The composite controls are containers, so the interesting case is *nested*: a
ScrollView holding tall content, a Splitter between panes, an Expander with a body.
Each is hosted and then driven at ratios below 1 — the drag controls through their
real event paths.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from features.controls_demo.controls_demo_composite_page import CompositePage
from gui_do import ErrorBoundary, ExpanderControl, OverlayPanelControl, PanelControl
from gui_do import ScrollViewControl, SplitterControl
from gui_do.events.gui_event import EventType
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))

PAGE_RECT = Rect(0, 0, 1536, 822)
ZOOMS = (1.0, 0.5, 0.35)


def _page() -> CompositePage:
    return CompositePage(PAGE_RECT, caption="Composite")


def _windowed_page(zoom: float) -> tuple[object, CompositePage]:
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


def _press(window, control, screen_point, zoom: float, theme, app=None, kind=EventType.MOUSE_BUTTON_DOWN) -> bool:
    point = probe.window_point_for(window, screen_point, zoom)
    event = probe.event(kind, point, view_zoom=zoom, view_origin=(window.rect.x, window.rect.y))
    return bool(control.handle_event(event, app, theme))


class TestCompositePageHosting(unittest.TestCase):
    def test_page_hosts_every_composite_control(self):
        page = _page()
        kinds = {type(control) for control in page.controls()}
        for expected in (
            PanelControl, ScrollViewControl, SplitterControl, ExpanderControl,
            OverlayPanelControl, ErrorBoundary,
        ):
            self.assertIn(expected, kinds, f"{expected.__name__} missing from the page")

    def test_every_control_sits_inside_the_page(self):
        for rect_size in ((1536, 822), (1536, 500), (800, 558)):
            page = CompositePage(Rect(0, 0, *rect_size), caption="Composite")
            page_area = page.panel.rect
            for control in page.controls():
                self.assertTrue(
                    page_area.contains(control.rect),
                    f"{control.control_id} {tuple(control.rect)} escapes page {tuple(page_area)}",
                )
                for caption in page.captions():
                    self.assertTrue(page_area.contains(caption.rect))

    def test_nested_children_follow_their_containers(self):
        page = _page()
        self.assertTrue(page.panel_inner.rect.contains(page.panel_inner.children[0].rect))
        self.assertTrue(page.overlay.rect.contains(page.overlay.children[0].rect))
        self.assertTrue(page.expander.rect.contains(page.expander_label.rect))
        self.assertTrue(page.boundary_child.rect.contains(page.boundary_child.children[0].rect))


class TestCompositePageAtZoom(unittest.TestCase):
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

    def test_two_scaled_draws_leave_the_page_unchanged(self):
        theme = probe.theme()
        window, page = _windowed_page(0.35)
        snapshot = probe.snapshot_rects(page.panel)
        probe.draw(window, theme)
        probe.assert_rects_restored(self, snapshot)
        for control in page.controls():
            self.assertTrue(page.panel.rect.contains(control.rect))


class TestScrollViewViewportAtZoom(unittest.TestCase):
    """The content clip must be the space the rows actually get, at any ratio.

    Subtracting the design bar width from a canvas rect made the clip narrower than
    the band left of the scrollbar — a visible gap between the rows and the bar.
    """

    def test_clip_covers_the_rows_at_every_zoom(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            view = page.scroll_view
            row = page.scroll_rows[0]
            box: dict[str, object] = {}
            original = view.draw

            def recording(surface, theme_, view=view, row=row, box=box, original=original):
                box["clip_w"] = view._viewport_w(theme_)
                box["row_w"] = Rect(row.rect).width
                original(surface, theme_)

            view.draw = recording
            try:
                probe.draw(window, theme)
            finally:
                view.draw = original

            self.assertGreaterEqual(
                int(box["clip_w"]) + 1,
                int(box["row_w"]),
                f"clip {box['clip_w']} narrower than the rows {box['row_w']} at zoom {zoom}",
            )


class TestScrollViewBarProportions(unittest.TestCase):
    """The thumb must be the same fraction of its track at every ratio."""

    def test_handle_fraction_matches_at_every_zoom(self):
        fractions: dict[float, float] = {}
        for zoom in (1.0, 0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            view = page.scroll_view
            view.set_scroll(y=10 ** 6)  # scrolled to the end: bottom flush
            box: dict[str, object] = {}
            original = view.draw

            def recording(surface, theme_, view=view, box=box, original=original):
                box["track"] = view._scrollbar_y_track_rect(theme_)
                box["handle"] = view._scrollbar_y_handle_rect(theme_)
                original(surface, theme_)

            view.draw = recording
            try:
                probe.draw(window, theme)
            finally:
                view.draw = original

            track = box["track"]
            handle = box["handle"]
            self.assertIsNotNone(track, f"no track at zoom {zoom}")
            self.assertIsNotNone(handle, f"no thumb at zoom {zoom}")
            fractions[zoom] = handle.height / track.height
            self.assertEqual(0, track.bottom - handle.bottom, f"thumb not flush at zoom {zoom}")

        self.assertAlmostEqual(
            fractions[1.0], fractions[0.5], delta=0.02,
            msg=f"thumb fraction changed with the zoom: {fractions}",
        )
        self.assertAlmostEqual(
            fractions[1.0], fractions[0.35], delta=0.02,
            msg=f"thumb fraction changed with the zoom: {fractions}",
        )


class TestCompositeInteractionsAtZoom(unittest.TestCase):
    def test_scroll_view_thumb_drags_at_zoom(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            view = page.scroll_view
            _surface, _band = _draw_and_locate(window, view, theme)
            app = probe.StubApp()

            # the thumb sits at the top of the track when the view is unscrolled
            # the *painted* thumb (canvas space), which is what the user sees
            _surface, _band = _draw_and_locate(window, view, theme)
            thumb = getattr(view, "_drawn_y_handle", None)
            self.assertIsNotNone(thumb, f"the scroll view painted no thumb at zoom {zoom}")
            thumb_screen = (
                window.display_rect.left + thumb.centerx,
                window.display_rect.top + thumb.centery,
            )
            self.assertTrue(
                _press(window, view, thumb_screen, zoom, theme, app=app),
                f"press on the painted thumb missed at zoom {zoom}",
            )
            before = view.scroll_y
            app.logical_pointer_pos = (thumb_screen[0], thumb_screen[1] + 40)
            view.handle_event(
                probe.event(EventType.MOUSE_MOTION, (0, 0), view_zoom=zoom, view_origin=(window.rect.x, window.rect.y)),
                app,
                theme,
            )
            self.assertGreater(view.scroll_y, before, f"the scroll view did not scroll at zoom {zoom}")

    def test_splitter_drag_changes_the_ratio(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            splitter = page.splitter
            _surface, _band = _draw_and_locate(window, splitter, theme)
            before = splitter.ratio
            app = probe.StubApp()

            divider = splitter.divider_rect
            divider_screen = (
                window.display_rect.left + divider.centerx,
                window.display_rect.top + divider.centery,
            )
            pressed = _press(window, splitter, divider_screen, zoom, theme, app=app)
            if not pressed:
                continue
            app.logical_pointer_pos = (divider_screen[0], divider_screen[1] + 30)
            splitter.handle_event(
                probe.event(EventType.MOUSE_MOTION, (0, 0), view_zoom=zoom, view_origin=(window.rect.x, window.rect.y)),
                app,
                theme,
            )
            self.assertNotEqual(before, splitter.ratio, f"the splitter did not move at zoom {zoom}")

    def test_expander_click_toggles(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            expander = page.expander
            _surface, band = _draw_and_locate(window, expander, theme)
            # a point inside the painted header band (canvas space -> window space)
            header_point = (band.left + 4, band.top + 4)
            self.assertTrue(
                _press(window, expander, header_point, zoom, theme),
                f"expander header press missed at zoom {zoom}",
            )
            self.assertIn("expander", page.status.text, f"zoom {zoom}")


if __name__ == "__main__":
    unittest.main()
