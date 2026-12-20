"""Slider behaviour inside a render-zoomed window (stage 2, PD-4).

The slider already derives its thumb from the value (no press-time draw cache);
what it still did was measure the handle in design pixels, so inside a zoomed
window the thumb kept its design size and outgrew its own track.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.controls.input.slider_control import SliderControl
from gui_do.events.gui_event import EventType
from gui_do.layout.layout_axis import LayoutAxis
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))


def _slider(value: float = 25.0) -> SliderControl:
    slider = SliderControl("sl", Rect(0, 200, 400, 18), LayoutAxis.HORIZONTAL, 0.0, 100.0, value)
    slider.handle_size = 16
    return slider


def _drawn_handle(slider: SliderControl, window, theme) -> tuple[Rect, Rect]:
    captured: dict[str, Rect] = {}
    original = slider.draw

    def recording(surface, theme_):
        captured["track"] = Rect(slider.rect)
        captured["handle"] = Rect(slider.handle_rect(theme_))
        original(surface, theme_)

    slider.draw = recording
    try:
        probe.draw(window, theme)
    finally:
        slider.draw = original
    return captured["handle"], captured["track"]


class TestSliderThumbAtZoom(unittest.TestCase):
    def test_handle_length_tracks_the_zoom(self):
        for zoom in probe.ZOOMS:
            theme = probe.theme()
            slider = _slider()
            window = probe.windowed(slider, zoom)
            handle, _track = _drawn_handle(slider, window, theme.scaled(zoom))
            expected = max(1, round(16 * zoom))
            self.assertEqual(
                expected,
                handle.width,
                f"thumb width {handle.width} at zoom {zoom}, expected {expected}",
            )

    def test_thumb_stays_inside_the_track_at_every_zoom(self):
        for zoom in probe.ZOOMS:
            theme = probe.theme()
            slider = _slider(value=75.0)
            window = probe.windowed(slider, zoom)
            handle, track = _drawn_handle(slider, window, theme.scaled(zoom))
            self.assertTrue(
                Rect(track).contains(handle),
                f"thumb {tuple(handle)} escapes track {tuple(track)} at zoom {zoom}",
            )

    def test_value_position_tracks_the_zoom(self):
        ratios = {}
        for zoom in (1.0, 0.5):
            theme = probe.theme()
            slider = _slider(value=50.0)
            window = probe.windowed(slider, zoom)
            handle, track = _drawn_handle(slider, window, theme.scaled(zoom))
            ratios[zoom] = handle.centerx / max(1, track.width)
        self.assertAlmostEqual(ratios[1.0], ratios[0.5], delta=0.05)


class TestSliderDragAtZoom(unittest.TestCase):
    def test_drag_updates_the_value_and_keeps_the_thumb_in_the_track(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            slider = _slider(value=25.0)
            window = probe.windowed(slider, zoom)
            app = probe.StubApp()
            handle = slider.handle_rect()

            self.assertTrue(
                slider.handle_event(
                    probe.event(EventType.MOUSE_BUTTON_DOWN, handle.center), app, theme.scaled(zoom)
                ),
                "press on the thumb must latch",
            )
            target_x = slider.rect.left + int(slider.rect.width * 0.8)
            app.logical_pointer_pos = (target_x, slider.rect.centery)
            slider.handle_event(
                probe.event(EventType.MOUSE_MOTION, (target_x, slider.rect.centery)),
                app,
                theme.scaled(zoom),
            )

            self.assertGreater(slider.value, 25.0, "the drag must raise the value")
            drawn, track = _drawn_handle(slider, window, theme.scaled(zoom))
            self.assertTrue(Rect(track).contains(drawn), f"drag thumb escaped at zoom {zoom}")


if __name__ == "__main__":
    unittest.main()
