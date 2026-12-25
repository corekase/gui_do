"""Scrollbar behaviour inside a render-zoomed window (stage 2, PD-1/PD-2).

PD-1: the drawn thumb used the press-time drag pixel, which lives in window space,
      so inside a zoomed draw it painted outside its own track.
PD-2: the thumb's minimum length was a design-pixel floor, so at deep zoom the
      thumb stopped shrinking with the track.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.controls.input.scrollbar_control import ScrollbarControl
from gui_do.events.gui_event import EventType
from gui_do.layout.layout_axis import LayoutAxis
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))


def _bar(
    *,
    rect: Rect | None = None,
    content: int = 1000,
    viewport: int = 400,
    offset: int = 0,
) -> ScrollbarControl:
    return ScrollbarControl(
        "sb",
        Rect(0, 200, 400, 18) if rect is None else Rect(rect),
        LayoutAxis.HORIZONTAL,
        content_size=content,
        viewport_size=viewport,
        offset=offset,
    )


def _drawn_handle(bar: ScrollbarControl, window, zoom: float) -> tuple[Rect, Rect]:
    """(handle, track) as they were drawn inside the window canvas."""
    captured: dict[str, Rect] = {}
    original = bar.draw

    def recording(surface, theme):
        # Read the geometry the draw itself would paint, in that draw's space.
        captured["track"] = Rect(bar.rect)
        captured["handle"] = Rect(bar.handle_rect(theme))
        original(surface, theme)

    bar.draw = recording
    try:
        probe.draw(window, probe.theme())
    finally:
        bar.draw = original
    return captured["handle"], captured["track"]


class TestScrollbarThumbAtRest(unittest.TestCase):
    def test_thumb_length_tracks_the_zoom(self):
        # viewport 60 of content 1000: the ratio-derived thumb is short enough that
        # a design-pixel floor would distort it at deep zoom.
        ratios = {}
        for zoom in (1.0, 0.5, 0.25):
            bar = _bar(viewport=60)
            window = probe.windowed(bar, zoom)
            probe.assert_zoomed(self, zoom) if zoom < 1.0 else None
            handle, track = _drawn_handle(bar, window, zoom)
            ratios[zoom] = handle.width / track.width
        self.assertAlmostEqual(ratios[1.0], ratios[0.5], delta=0.02)
        self.assertAlmostEqual(ratios[1.0], ratios[0.25], delta=0.02)

    def test_thumb_stays_inside_the_track_at_every_zoom(self):
        for zoom in probe.ZOOMS:
            bar = _bar(offset=500)
            window = probe.windowed(bar, zoom)
            handle, track = _drawn_handle(bar, window, zoom)
            self.assertTrue(
                Rect(track).contains(handle),
                f"thumb {tuple(handle)} escapes track {tuple(track)} at zoom {zoom}",
            )


class TestScrollbarDragAtZoom(unittest.TestCase):
    def _dragged(self, zoom: float) -> tuple[ScrollbarControl, object, object]:
        bar = _bar()
        window = probe.windowed(bar, zoom)
        app = probe.StubApp()
        handle = bar.handle_rect()
        pressed = bar.handle_event(probe.event(EventType.MOUSE_BUTTON_DOWN, handle.center), app, probe.theme())
        self.assertTrue(pressed, "press on the thumb must latch")
        self.assertTrue(bar.dragging)
        # Move along the track: the capture reports the screen pointer.
        target_window_x = bar.rect.left + int(bar.rect.width * 0.75)
        app.logical_pointer_pos = (target_window_x, bar.rect.centery)
        bar.handle_event(probe.event(EventType.MOUSE_MOTION, (target_window_x, bar.rect.centery)), app, probe.theme())
        return bar, window, app

    def test_drawn_thumb_stays_inside_the_track_mid_drag(self):
        for zoom in (0.5, 0.35):
            bar, window, _app = self._dragged(zoom)
            self.assertGreater(bar.offset, 0, "the drag must move the offset")
            handle, track = _drawn_handle(bar, window, zoom)
            self.assertTrue(
                Rect(track).contains(handle),
                f"mid-drag thumb {tuple(handle)} escapes track {tuple(track)} at zoom {zoom}",
            )

    def test_offset_survives_the_release(self):
        bar, _window, app = self._dragged(0.5)
        offset_before = bar.offset
        bar.handle_event(probe.event(EventType.MOUSE_BUTTON_UP, app.logical_pointer_pos), app, probe.theme())
        self.assertFalse(bar.dragging)
        self.assertAlmostEqual(offset_before, bar.offset, delta=max(2, offset_before * 0.05))


class TestScrollbarPressFallbackAtDisplayScale(unittest.TestCase):
    """PD-26: the press-path handle and the press fallback resolved the thumb at
    DESIGN size while the paint resolves the minimum at the display scale —
    a pre-draw press over the painted thumb missed (the slider already carries
    the theme-aware pattern; the scrollbar lagged)."""

    def test_pre_draw_press_hits_the_resolved_thumb(self):
        theme_ = probe.scaled_theme(2.0)
        # viewport 10 of content 1000: the ratio thumb (4px) is shorter than the
        # minimum floor, so the resolved minimum (24 at 2x) decides the geometry.
        bar = _bar(rect=Rect(0, 0, 400, 18), content=1000, viewport=10)
        app = probe.StubApp()
        pressed = bar.handle_event(
            probe.event(EventType.MOUSE_BUTTON_DOWN, (20, 9)), app, theme_
        )
        self.assertTrue(pressed, "pre-draw press over the painted thumb must latch")
        self.assertTrue(bar.dragging)
        self.assertEqual(bar._handle_length(theme_), 24)


if __name__ == "__main__":
    unittest.main()
