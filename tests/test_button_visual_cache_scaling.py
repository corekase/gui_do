"""The button's visual cache must not thrash between zoomed and native draws.

A render-zoomed window alternates between drawing its subtree at a ratio and at
natural size; with a cache keyed only on the size, every frame rebuilt both
variants (a rounded button flood-fills its backdrop, so this is the expensive
path). The ratio is now part of the key and a few sets are kept.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.controls.input.button_control import ButtonControl
from gui_do.graphics.built_in_factory import BuiltInGraphicsFactory
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))


class _CountingFactory(BuiltInGraphicsFactory):
    def __init__(self, theme, scale: float = 1.0) -> None:
        super().__init__(theme, scale=scale)
        self.builds = 0

    def build_interactive_visuals(self, style, text, rect, *, font_role="body"):
        self.builds += 1
        return super().build_interactive_visuals(style, text, rect, font_role=font_role)


class TestButtonVisualCache(unittest.TestCase):
    def _button(self) -> ButtonControl:
        return ButtonControl("btn", Rect(0, 0, 120, 32), "Apply")

    def test_alternating_zoom_and_native_draws_reuse_both_visual_sets(self):
        theme = probe.theme()
        counted = _CountingFactory(theme, scale=1.0)
        theme.graphics_factory = counted
        button = self._button()
        surface = pygame.Surface((160, 60), pygame.SRCALPHA)

        button.draw(surface, theme)                     # native
        button.draw(surface, theme.scaled(0.5))         # half size
        builds_after_two = counted.builds
        for _ in range(3):
            button.draw(surface, theme)
            button.draw(surface, theme.scaled(0.5))

        self.assertEqual(
            builds_after_two,
            counted.builds,
            "a zoomed window redrew the button's bitmaps on every frame",
        )

    def test_cache_does_not_freeze_after_a_text_change(self):
        theme = probe.theme()
        counted = _CountingFactory(theme, scale=1.0)
        theme.graphics_factory = counted
        button = self._button()
        surface = pygame.Surface((160, 60), pygame.SRCALPHA)

        button.draw(surface, theme)
        builds_after_first = counted.builds
        button.text = "Cancel"
        button.draw(surface, theme)

        self.assertGreater(counted.builds, builds_after_first, "a new label must rebuild")

    def test_cache_stays_bounded(self):
        theme = probe.theme()
        button = self._button()
        surface = pygame.Surface((160, 60), pygame.SRCALPHA)
        for step in range(20):
            button.draw(surface, theme.scaled(0.4 + step * 0.02))
        self.assertLessEqual(len(button._visuals_cache), 8)


if __name__ == "__main__":
    unittest.main()
