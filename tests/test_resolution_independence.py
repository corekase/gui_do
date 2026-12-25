"""Acceptance probe: the demo layout is resolution-independent (Stage 7).

Builds the demo scene twice — once at 1080p (identity against the 1920x1080
reference) and once at 4K (reference 1920x1080) — and proves the user's bar:

* the virtual layout is identical (every spec-driven physical rect at 4K is
  exactly twice its 1080p rect);
* font point sizes are 2x (crisp 2x glyphs, not upscaled bitmaps);
* chrome metrics (menu strip height, task-panel geometry channel) are 2x.
"""
from __future__ import annotations

import dataclasses
import unittest

import pygame

from gui_do import WindowControl, bootstrap


def _bootstrap_demo(display_size: tuple[int, int], reference: tuple[int, int] | None):
    from features.config import BOOTSTRAP

    config = dataclasses.replace(
        BOOTSTRAP, display_size=display_size, virtual_resolution=reference
    )

    class Host:
        pass

    host = Host()
    bootstrap(host, config)
    return host


class TestResolutionIndependenceParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        cls.identity = _bootstrap_demo((1920, 1080), (1920, 1080))
        cls.four_k = _bootstrap_demo((3840, 2160), (1920, 1080))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def _windows(self, host) -> dict[str, WindowControl]:
        return {
            c.control_id: c
            for c in host.root.children
            if isinstance(c, WindowControl)
        }

    def test_scale_factors(self):
        self.assertTrue(self.identity.virtual_resolution.is_identity)
        self.assertEqual(self.four_k.virtual_resolution.scale_factor, 2.0)
        self.assertEqual(self.four_k.screen_rect.size, (3840, 2160))

    def test_menu_strip_parity(self):
        strip_1080 = self.identity.desktop_menu_bar
        strip_4k = self.four_k.desktop_menu_bar
        self.assertEqual(strip_1080.rect.height, 28)
        self.assertEqual(strip_4k.rect.height, strip_1080.rect.height * 2)
        self.assertEqual(strip_4k.rect.width, strip_1080.rect.width * 2)

    def test_screen_title_position_parity(self):
        title_1080 = self.identity.screen_title
        title_4k = self.four_k.screen_title
        self.assertEqual(
            (title_4k.rect.x, title_4k.rect.y),
            (title_1080.rect.x * 2, title_1080.rect.y * 2),
        )

    def test_window_geometry_parity(self):
        windows_1080 = self._windows(self.identity)
        windows_4k = self._windows(self.four_k)
        self.assertEqual(set(windows_1080), set(windows_4k))
        for key, win_1080 in windows_1080.items():
            win_4k = windows_4k[key]
            if key == "opt_out_test_window":
                # Text-driven window: font metrics are not strictly linear
                # across pixel sizes, so it scales up but is not asserted to
                # double exactly (see tests/test_spec_geometry_resolution.py).
                self.assertGreater(win_4k.rect.width, win_1080.rect.width)
                continue
            self.assertEqual(
                win_4k._content_size,
                (win_1080._content_size[0] * 2, win_1080._content_size[1] * 2),
                msg=f"window {key} content size not exactly 2x",
            )

    def test_screen_title_font_size_parity(self):
        title_1080 = self.identity.screen_title
        title_4k = self.four_k.screen_title
        # The label's font_size channel holds the DESIGN size; the draw
        # channel resolves it exactly once. The builder pre-resolving it made
        # the title render at 4x on 4K ("twice as large" vs 1080p).
        self.assertEqual(title_1080.font_size, 64)
        self.assertEqual(title_4k.font_size, 64)

    def test_screen_title_renders_at_2x_not_4x(self):
        def rendered_height(host):
            title = host.screen_title
            surface = pygame.Surface(host.screen_rect.size)
            title.draw(surface, host.app.theme)
            return title._rendered_surface.get_height()

        h_1080 = rendered_height(self.identity)
        h_4k = rendered_height(self.four_k)
        # 2x crisp glyphs, not the double-resolved 4x.
        self.assertAlmostEqual(h_4k / h_1080, 2.0, delta=0.15)

    def test_font_point_size_parity(self):
        fonts_1080 = self.identity.app.theme.fonts
        fonts_4k = self.four_k.app.theme.fonts
        self.assertEqual(fonts_1080.display_scale, 1.0)
        self.assertEqual(fonts_4k.display_scale, 2.0)
        for role in ("default", "title"):
            inst_1080 = fonts_1080.font_instance(role)
            inst_4k = fonts_4k.font_instance(role)
            self.assertEqual(
                inst_4k.point_size,
                inst_1080.point_size * 2,
                msg=f"role {role} point size not exactly 2x",
            )

    def test_chrome_display_scale_parity(self):
        self.assertEqual(self.identity.app.theme.display_scale, 1.0)
        self.assertEqual(self.identity.app.graphics_factory.scale, 1.0)
        self.assertEqual(self.four_k.app.theme.display_scale, 2.0)
        self.assertEqual(self.four_k.app.graphics_factory.scale, 2.0)


if __name__ == "__main__":
    unittest.main()
