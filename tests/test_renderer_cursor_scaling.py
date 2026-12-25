"""Cursor painting must scale with the display scale (resolution independence).

Regression: the hardware cursor is hidden (``pygame.mouse.set_visible(False)``)
and the renderer blits a software cursor surface at its stored design size —
on a 4K session (display scale 2.0) a 12px cursor rendered at half its
intended size. The renderer must scale the cursor surface *and* its hotspot
by the session display scale, exactly once.
"""

import os
import tempfile
import unittest

import pygame

from gui_do.app.renderer import Renderer
from gui_do.app.virtual_resolution import VirtualResolution


class TestCursorScaling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pygame.get_init():
            pygame.init()
        if not pygame.font.get_init():
            pygame.font.init()
        if pygame.display.get_surface() is None:
            pygame.display.set_mode((1, 1))

    @classmethod
    def setUp(cls):
        # A real 12x12 cursor asset so register_cursor loads cleanly (no
        # fallback-path noise in test output).
        cls._asset_dir = tempfile.TemporaryDirectory()
        cls.asset_path = os.path.join(cls._asset_dir.name, "cursor.png")
        surface = pygame.Surface((12, 12), pygame.SRCALPHA)
        surface.fill((255, 255, 255, 255))
        pygame.image.save(surface, cls.asset_path)

    @classmethod
    def tearDown(cls):
        cls._asset_dir.cleanup()

    def _cursor_surface(self):
        surface = pygame.Surface((12, 12), pygame.SRCALPHA)
        surface.fill((255, 255, 255, 255))
        return surface

    def test_scaled_cursor_doubles_surface_and_hotspot(self):
        renderer = Renderer()
        scaled, hotspot = renderer._scaled_cursor(self._cursor_surface(), (2, 3), 2.0)
        self.assertEqual(scaled.get_size(), (24, 24))
        # The hotspot marks the cursor tip; it scales so the tip still lands
        # on the pointer after the surface grows.
        self.assertEqual(hotspot, (4, 6))

    def test_scaled_cursor_identity_scale_returns_source_untouched(self):
        renderer = Renderer()
        source = self._cursor_surface()
        scaled, hotspot = renderer._scaled_cursor(source, (2, 3), 1.0)
        self.assertIs(scaled, source)
        self.assertEqual(hotspot, (2, 3))

    def test_scaled_cursor_is_cached_per_source_and_scale(self):
        renderer = Renderer()
        source = self._cursor_surface()
        first, _ = renderer._scaled_cursor(source, (0, 0), 2.0)
        second, _ = renderer._scaled_cursor(source, (0, 0), 2.0)
        self.assertIs(first, second)
        # A different source surface must not reuse the cache entry.
        other, _ = renderer._scaled_cursor(self._cursor_surface(), (0, 0), 2.0)
        self.assertIsNot(first, other)

    def test_cursor_scale_reads_virtual_resolution(self):
        app = type(
            "_App",
            (),
            {"virtual_resolution": VirtualResolution.for_display((3840, 2160), (1920, 1080))},
        )()
        self.assertEqual(Renderer._cursor_scale(app), 2.0)

    def test_cursor_scale_without_virtual_resolution_is_one(self):
        self.assertEqual(Renderer._cursor_scale(object()), 1.0)

    def test_render_blits_cursor_scaled_by_display_scale(self):
        from gui_do.app.gui_application import GuiApplication

        surface = pygame.Surface((3840, 2160))
        app = GuiApplication(
            surface,
            virtual_resolution=VirtualResolution.for_display((3840, 2160), (1920, 1080)),
        )
        # A 12x12 asset registers at design size; the renderer must scale it
        # to 24x24 for the 4K session.
        app.register_cursor("default", self.asset_path)
        app.set_cursor("default")
        app.draw()
        cache = app.renderer._cursor_cache
        self.assertIsNotNone(cache)
        _source, scale, scaled, _hotspot = cache
        self.assertEqual(scale, 2.0)
        self.assertEqual(scaled.get_size(), (24, 24))

    def test_render_keeps_cursor_at_design_size_when_scale_is_one(self):
        from gui_do.app.gui_application import GuiApplication

        surface = pygame.Surface((1920, 1080))
        app = GuiApplication(
            surface,
            virtual_resolution=VirtualResolution.for_display((1920, 1080), (1920, 1080)),
        )
        app.register_cursor("default", self.asset_path)
        app.set_cursor("default")
        app.draw()
        cache = app.renderer._cursor_cache
        self.assertIsNotNone(cache)
        source, scale, scaled, _hotspot = cache
        self.assertEqual(scale, 1.0)
        self.assertIs(scaled, source)
        self.assertEqual(scaled.get_size(), (12, 12))


if __name__ == "__main__":
    unittest.main()
