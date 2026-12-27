"""Font/paint channel agreement for per-feature virtual resolution.

A window whose geometry resolves through its own feature-reference profile
must hand its content children a theme whose factory resolves at that same
scale — otherwise button rects grow with the profile while their fonts stay
at the session scale (the two-channel mismatch). These probes pin the
composition contract:

- ``ScaledThemeView.scaled()`` *composes* ratios (feature ratio layers under
  the window's render zoom instead of resetting to an absolute ratio);
- the font size resolves exactly once as ``design * effective_scale`` where
  ``effective_scale = composed_ratio * display_scale``;
- a window without a feature profile hands children the session theme
  unchanged (identity-scale expectations stay byte-identical).
"""

from __future__ import annotations

import unittest

import pygame

from gui_do.app.virtual_resolution import VirtualResolution
from gui_do.controls.base.ui_node import UiNode
from gui_do.theme.color_theme import ScaledThemeView
from tests import scaling_probe as probe

pygame.init()
probe.ensure_display()

# Life's reference calibration: 1280x720 authored against a 1920x1080 display.
_LIFE_PROFILE = VirtualResolution.for_display((1920, 1080), (1280, 720))


class _ThemeCapture(UiNode):
    """Records the graphics-factory scale of the theme it is drawn with."""

    def __init__(self) -> None:
        super().__init__("capture", pygame.Rect(0, 0, 40, 20))
        self.factory_scale: float | None = None
        self.body_point_size: int | None = None

    def draw(self, surface, theme) -> None:
        factory = theme.graphics_factory
        self.factory_scale = float(factory.scale)
        self.body_point_size = factory.fonts.font_instance("body").point_size
        super().draw(surface, theme)


class TestScaledViewComposition(unittest.TestCase):
    def test_composing_scaled_view_layers_ratio_without_losing_parent(self):
        theme = probe.theme()
        theme.display_scale = 2.0
        view = theme.scaled(0.5)
        composed = view.scaled(3.0)
        self.assertIsInstance(composed, ScaledThemeView)
        self.assertEqual(composed.text_scale, 1.5)
        # Effective factory scale = composed ratio * display scale.
        self.assertEqual(composed.graphics_factory.scale, 3.0)

    def test_font_size_resolves_exactly_once(self):
        theme = probe.theme()
        theme.display_scale = 2.0
        composed = theme.scaled(0.5).scaled(3.0)
        # design 16 * effective 3.0 = 48: the display scale and the view
        # ratio must each apply once, never twice.
        self.assertEqual(composed.graphics_factory.fonts.font_instance("body").point_size, 48)


class TestWindowFeatureZoomHandoff(unittest.TestCase):
    def _drawn_capture(self, zoom: float, profile: VirtualResolution | None) -> _ThemeCapture:
        theme = probe.theme()
        theme.display_scale = 1.0
        window = probe.make_window(zoom, size=(400, 300))
        if profile is not None:
            window.set_virtual_resolution(profile)
        capture = _ThemeCapture()
        window.add_child(capture)
        probe.draw(window, theme)
        return capture

    def test_at_rest_child_factory_resolves_at_feature_scale(self):
        capture = self._drawn_capture(1.0, _LIFE_PROFILE)
        self.assertEqual(capture.factory_scale, 1.5)
        self.assertEqual(capture.body_point_size, 24)  # 16 * 1.5

    def test_animation_composes_feature_ratio_under_render_zoom(self):
        capture = self._drawn_capture(0.5, _LIFE_PROFILE)
        self.assertEqual(capture.factory_scale, 0.75)
        self.assertEqual(capture.body_point_size, 12)  # 16 * 0.75

    def test_window_without_profile_keeps_session_theme(self):
        capture = self._drawn_capture(1.0, None)
        self.assertEqual(capture.factory_scale, 1.0)
        self.assertEqual(capture.body_point_size, 16)


if __name__ == "__main__":
    unittest.main()
