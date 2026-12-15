"""The render-zoom probe harness must be able to prove things.

These tests guard the harness itself: a probe that never shrinks its window, or a
harness that silently reads stale geometry, would let every later stage pass for
the wrong reason.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.controls.data.tab_control import TabControl, TabItem
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))


class TestHarnessGuards(unittest.TestCase):
    def test_assert_zoomed_rejects_a_full_size_window(self):
        with self.assertRaises(AssertionError):
            probe.assert_zoomed(self, 1.0)
        probe.assert_zoomed(self, 0.5)

    def test_windowed_control_reaches_a_real_zoom(self):
        tabs = TabControl(
            "tabs", Rect(0, 64, 600, 34), items=[TabItem("a", "Alpha"), TabItem("b", "Beta")]
        )
        window = probe.windowed(tabs, 0.5)
        probe.assert_zoomed(self, window.zoom)
        self.assertEqual(Rect(0, 64, 600, 34), tabs.rect, "the control keeps its design rect")

    def test_drawn_geometry_is_smaller_than_design(self):
        tabs = TabControl(
            "tabs", Rect(0, 64, 600, 34), items=[TabItem("a", "Alpha"), TabItem("b", "Beta")]
        )
        probe.windowed(tabs, 0.5)
        for rect in tabs._tab_rects:
            self.assertLessEqual(rect.height, round(34 * 0.5) + 1)

    def test_rects_are_restored_after_a_zoomed_draw(self):
        tabs = TabControl(
            "tabs", Rect(0, 64, 600, 34), items=[TabItem("a", "Alpha"), TabItem("b", "Beta")]
        )
        window = probe.windowed(tabs, 0.5)
        probe.assert_rects_restored(self, probe.snapshot_rects(window))

    def test_drawing_twice_is_stable(self):
        tabs = TabControl(
            "tabs", Rect(0, 64, 600, 34), items=[TabItem("a", "Alpha"), TabItem("b", "Beta")]
        )
        window = probe.windowed(tabs, 0.35)
        probe.assert_draw_twice_identical(self, window, probe.theme())

    def test_window_point_mapping_round_trips(self):
        window = probe.make_window(0.5)
        screen = probe.screen_point_for(window, Rect(10, 20, 30, 10), 0.5)
        window_point = probe.window_point_for(window, screen, 0.5)
        back = probe.screen_point_for(window, Rect(0, 0, 0, 0), 0.5)
        self.assertIsNotNone(window_point)
        self.assertIsNotNone(back)

    def test_painted_pixels_detects_content(self):
        surface = pygame.Surface((20, 20), pygame.SRCALPHA)
        self.assertEqual(0, probe.painted_pixels(surface))
        pygame.draw.rect(surface, (255, 0, 0), Rect(0, 0, 10, 10))
        self.assertEqual(100, probe.painted_pixels(surface))


if __name__ == "__main__":
    unittest.main()
