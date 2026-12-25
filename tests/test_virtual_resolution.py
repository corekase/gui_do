"""Tests for gui_do.app.virtual_resolution."""
from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError

from pygame import Rect

from gui_do.app.virtual_resolution import AspectPolicy, VirtualResolution


class TestIdentity(unittest.TestCase):
    def test_matching_sizes_are_identity(self):
        vr = VirtualResolution.for_display((1920, 1080))
        self.assertTrue(vr.is_identity)
        self.assertEqual(vr.scale_factor, 1.0)
        self.assertEqual(vr.offset, (0, 0))
        self.assertEqual(vr.resolve(50), 50)
        self.assertEqual(vr.virtual_to_physical_point((100, 40)), (100, 40))
        self.assertEqual(vr.virtual_to_physical_rect(Rect(10, 20, 30, 40)), Rect(10, 20, 30, 40))

    def test_for_display_defaults_reference_to_display(self):
        vr = VirtualResolution.for_display((1280, 720))
        self.assertEqual(vr.reference_size, (1280, 720))
        self.assertTrue(vr.is_identity)

    def test_content_rect_matches_display_when_identity(self):
        vr = VirtualResolution.for_display((1920, 1080))
        self.assertEqual(vr.content_rect.size, (1920, 1080))


class TestFitScaling(unittest.TestCase):
    def setUp(self):
        self.vr = VirtualResolution.for_display((3840, 2160), (1920, 1080))

    def test_uniform_double_scale(self):
        self.assertFalse(self.vr.is_identity)
        self.assertEqual(self.vr.scale_factor, 2.0)
        self.assertEqual(self.vr.scale_x, 2.0)
        self.assertEqual(self.vr.scale_y, 2.0)
        self.assertEqual(self.vr.offset, (0, 0))

    def test_resolve_doubles_metrics(self):
        self.assertEqual(self.vr.resolve(28), 56)
        self.assertEqual(self.vr.resolve(14), 28)
        self.assertEqual(self.vr.resolve(0.4), 1)  # floor of one physical pixel

    def test_point_conversions(self):
        self.assertEqual(self.vr.virtual_to_physical_point((100, 50)), (200, 100))
        self.assertEqual(self.vr.physical_to_virtual_point((200, 100)), (100, 50))

    def test_rect_conversions(self):
        rect = Rect(24, 36, 620, 656)
        scaled = self.vr.virtual_to_physical_rect(rect)
        self.assertEqual(scaled, Rect(48, 72, 1240, 1312))
        self.assertEqual(self.vr.physical_to_virtual_rect(scaled), rect)

    def test_size_and_delta_conversions(self):
        self.assertEqual(self.vr.virtual_to_physical_size((600, 28)), (1200, 56))
        self.assertEqual(self.vr.physical_to_virtual_size((1200, 56)), (600, 28))
        self.assertEqual(self.vr.virtual_to_physical_delta((-10, 5)), (-20, 10))
        self.assertEqual(self.vr.physical_to_virtual_delta((-20, 10)), (-10, 5))

    def test_round_trip_point(self):
        for point in [(0, 0), (1, 1), (1919, 1079), (960, 540), (17, 431)]:
            self.assertEqual(self.vr.physical_to_virtual_point(self.vr.virtual_to_physical_point(point)), point)

    def test_half_scale(self):
        vr = VirtualResolution.for_display((960, 540), (1920, 1080))
        self.assertEqual(vr.scale_factor, 0.5)
        self.assertEqual(vr.resolve(28), 14)
        self.assertEqual(vr.virtual_to_physical_rect(Rect(0, 0, 100, 100)), Rect(0, 0, 50, 50))

    def test_minimum_size_floor(self):
        vr = VirtualResolution.for_display((100, 100), (1920, 1080))
        self.assertEqual(vr.virtual_to_physical_size((1920, 1080))[0] >= 1, True)
        self.assertGreaterEqual(vr.virtual_to_physical_size((0, 0))[0], 1)


class TestAspectMismatch(unittest.TestCase):
    def test_fit_letterboxes_wider_display(self):
        # 2560x1080 display, 1920x1080 reference: uniform scale stays 1.0,
        # content is centered with 320px bars on each side.
        vr = VirtualResolution.for_display((2560, 1080), (1920, 1080), AspectPolicy.FIT)
        self.assertEqual(vr.scale_factor, 1.0)
        self.assertEqual(vr.offset, (320, 0))
        self.assertEqual(vr.content_rect, Rect(320, 0, 1920, 1080))
        self.assertEqual(vr.virtual_to_physical_point((0, 0)), (320, 0))
        self.assertEqual(vr.physical_to_virtual_point((320, 0)), (0, 0))
        self.assertEqual(vr.physical_to_virtual_point((640, 100)), (320, 100))

    def test_fit_letterboxes_taller_display(self):
        # 1920x1200 display, 1920x1080 reference: 60px bars top and bottom.
        vr = VirtualResolution.for_display((1920, 1200), (1920, 1080), AspectPolicy.FIT)
        self.assertEqual(vr.scale_factor, 1.0)
        self.assertEqual(vr.offset, (0, 60))
        self.assertEqual(vr.virtual_to_physical_point((10, 0)), (10, 60))

    def test_fit_uniform_scale_with_bars(self):
        # 3840x2400 display, 1920x1080 reference: scale 2.0 fits width,
        # height leaves 240px of bar split top/bottom.
        vr = VirtualResolution.for_display((3840, 2400), (1920, 1080), AspectPolicy.FIT)
        self.assertEqual(vr.scale_factor, 2.0)
        self.assertEqual(vr.content_rect, Rect(0, 120, 3840, 2160))
        self.assertEqual(vr.virtual_to_physical_point((0, 0)), (0, 120))

    def test_stretch_scales_per_axis(self):
        vr = VirtualResolution.for_display((2560, 1080), (1920, 1080), AspectPolicy.STRETCH)
        self.assertAlmostEqual(vr.scale_x, 2560 / 1920)
        self.assertEqual(vr.scale_y, 1.0)
        # Uniform factor is the conservative (smaller) axis for metrics.
        self.assertEqual(vr.scale_factor, 1.0)
        self.assertEqual(vr.resolve(28), 28)
        self.assertEqual(vr.virtual_to_physical_point((1920, 0)), (2560, 0))
        self.assertEqual(vr.virtual_to_physical_size((960, 100)), (1280, 100))

    def test_reference_aspect(self):
        vr = VirtualResolution.for_display((1920, 1080))
        self.assertAlmostEqual(vr.reference_aspect, 1920 / 1080)


class TestExpand(unittest.TestCase):
    """EXPAND (default): uniform scale, virtual canvas extended to fill."""

    def test_expand_is_the_default_policy(self):
        vr = VirtualResolution.for_display((3440, 1440), (1920, 1080))
        self.assertIs(vr.aspect_policy, AspectPolicy.EXPAND)
        self.assertEqual(VirtualResolution().aspect_policy, AspectPolicy.EXPAND)

    def test_wider_display_extends_virtual_width(self):
        # 21:9 display (3440x1440) vs 16:9 reference: uniform scale 1.333,
        # virtual canvas extended horizontally to 2580x1080, no letterbox.
        vr = VirtualResolution.for_display((3440, 1440), (1920, 1080))
        self.assertEqual(vr.scale_factor, 1.0 + 360.0 / 1080.0)  # 1440/1080
        self.assertEqual(vr.offset, (0, 0))
        self.assertEqual(vr.virtual_size, (2580, 1080))
        self.assertGreater(vr.virtual_size[0], vr.reference_size[0])
        self.assertEqual(vr.virtual_size[1], vr.reference_size[1])
        # The canvas fills the display exactly.
        self.assertEqual(
            vr.virtual_to_physical_size(vr.virtual_size),
            (3440, 1440),
        )

    def test_taller_display_extends_virtual_height(self):
        # 16:10 window (1280x800) vs 16:9 reference: scale 0.667,
        # virtual canvas extended vertically to 1920x1200.
        vr = VirtualResolution.for_display((1280, 800), (1920, 1080))
        self.assertAlmostEqual(vr.scale_factor, 1280.0 / 1920.0)
        self.assertEqual(vr.offset, (0, 0))
        self.assertEqual(vr.virtual_size, (1920, 1200))
        self.assertEqual(vr.virtual_size[0], vr.reference_size[0])
        self.assertGreater(vr.virtual_size[1], vr.reference_size[1])
        self.assertEqual(vr.virtual_to_physical_size(vr.virtual_size), (1280, 800))

    def test_matching_aspect_is_plain_uniform_scale(self):
        # Same aspect on any size: no extension, uniform scale only.
        vr = VirtualResolution.for_display((3840, 2160), (1920, 1080))
        self.assertEqual(vr.scale_factor, 2.0)
        self.assertEqual(vr.offset, (0, 0))
        self.assertEqual(vr.virtual_size, (1920, 1080))
        self.assertEqual(vr.content_rect, Rect(0, 0, 3840, 2160))

    def test_authoring_coordinates_are_stable(self):
        # Absolute authoring coordinates resolve identically under EXPAND on
        # any display: (0, 0) maps to the physical origin, and the reference
        # region is the minimum guaranteed authoring space.
        vr = VirtualResolution.for_display((1280, 800), (1920, 1080))
        self.assertEqual(vr.virtual_to_physical_point((0, 0)), (0, 0))
        self.assertEqual(vr.virtual_to_physical_point((1920, 1080)), (1280, 720))
        # The extended canvas still converts back through physical space.
        self.assertEqual(vr.physical_to_virtual_point((1280, 800)), (1920, 1200))

    def test_content_rect_fills_display(self):
        vr = VirtualResolution.for_display((3440, 1440), (1920, 1080))
        self.assertEqual(vr.content_rect, Rect(0, 0, 3440, 1440))

    def test_expand_value_string(self):
        vr = VirtualResolution((1920, 1080), (3440, 1440), aspect_policy="expand")
        self.assertEqual(vr.virtual_size, (2580, 1080))


class TestPolicyEnum(unittest.TestCase):
    def test_policy_accepts_value_strings(self):
        vr = VirtualResolution((1920, 1080), (3840, 2160), aspect_policy="stretch")
        self.assertEqual(vr.scale_x, 2.0)
        vr2 = VirtualResolution((1920, 1080), (2560, 1080), aspect_policy="fit")
        self.assertEqual(vr2.scale_factor, 1.0)

    def test_frozen(self):
        vr = VirtualResolution.for_display((3840, 2160), (1920, 1080))
        with self.assertRaises(FrozenInstanceError):
            vr.scale_x = 3.0  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
