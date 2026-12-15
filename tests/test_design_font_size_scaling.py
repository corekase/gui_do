"""Explicit (design) font sizes must resolve for the draw ratio.

After the scaled font view stopped applying its ratio twice, a size a caller sets
by hand is treated as *design* pixels and has to be resolved for the draw, or the
control renders at full size inside a shrunk window. These three controls took the
override straight to the font: Label, RichLabel, TextArea.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.controls.display.label_control import LabelControl
from gui_do.controls.display.rich_label_control import RichLabelControl
from gui_do.controls.input.text_area_control import TextAreaControl
from gui_do.graphics.built_in_factory import BuiltInGraphicsFactory
from gui_do.theme.color_theme import ColorTheme
from gui_do.theme.design_metrics import resolve_design_size

pygame.init()
pygame.display.set_mode((1, 1))

DESIGN_SIZE = 16


def _theme() -> ColorTheme:
    theme = ColorTheme()
    theme.register_font_role("body", size=DESIGN_SIZE)
    theme.graphics_factory = BuiltInGraphicsFactory(theme, scale=1.0)
    return theme


class TestLabelFontSize(unittest.TestCase):
    def _label(self) -> LabelControl:
        label = LabelControl("lbl", Rect(0, 0, 200, 40), "Display")
        label.font_size = DESIGN_SIZE
        return label

    def test_explicit_size_is_resolved_for_the_draw(self):
        theme = _theme()
        for zoom in (1.0, 0.5, 0.35):
            label = self._label()
            label.draw(pygame.Surface((label.rect.width, label.rect.height), pygame.SRCALPHA), theme.scaled(zoom))
            expected = resolve_design_size(theme.scaled(zoom), DESIGN_SIZE)
            rendered = label._rendered_surface
            self.assertIsNotNone(rendered)
            self.assertEqual(
                expected,
                label._render_key[2],
                f"label rendered at {label._render_key[2]} px instead of {expected} at zoom {zoom}",
            )

    def test_rendered_height_shrinks_with_the_zoom(self):
        theme = _theme()
        label = self._label()
        label.draw(pygame.Surface((200, 40), pygame.SRCALPHA), theme)
        base_h = label._rendered_surface.get_height()
        zoomed = self._label()
        zoomed.draw(pygame.Surface((200, 40), pygame.SRCALPHA), theme.scaled(0.5))
        self.assertLess(zoomed._rendered_surface.get_height(), base_h)


class TestRichLabelFontSize(unittest.TestCase):
    def test_explicit_size_is_resolved_for_the_draw(self):
        theme = _theme()
        label = RichLabelControl("rl", Rect(0, 0, 200, 60), "Display", font_size=DESIGN_SIZE)
        for zoom in (1.0, 0.5, 0.35):
            self.assertEqual(
                resolve_design_size(theme.scaled(zoom), DESIGN_SIZE),
                label._resolve_fs(theme.scaled(zoom)),
                f"rich label size off at zoom {zoom}",
            )

    def test_without_a_theme_the_design_size_stands(self):
        label = RichLabelControl("rl", Rect(0, 0, 200, 60), "Display", font_size=DESIGN_SIZE)
        self.assertEqual(DESIGN_SIZE, label._resolve_fs(None))

    def test_default_path_still_uses_the_scaled_font(self):
        theme = _theme()
        label = RichLabelControl("rl2", Rect(0, 0, 200, 60), "Display")
        view = theme.scaled(0.5)
        self.assertEqual(view.fonts.scaled_size(1.0), label._resolve_fs(view))


class TestTextAreaFontSize(unittest.TestCase):
    def test_explicit_size_is_resolved_for_the_draw(self):
        theme = _theme()
        area = TextAreaControl("ta", Rect(0, 0, 240, 96), value="text", font_size=DESIGN_SIZE)
        for zoom in (1.0, 0.5, 0.35):
            self.assertEqual(
                resolve_design_size(theme.scaled(zoom), DESIGN_SIZE),
                area._resolve_fs(theme.scaled(zoom)),
                f"text area size off at zoom {zoom}",
            )

    def test_without_a_theme_the_design_size_stands(self):
        area = TextAreaControl("ta", Rect(0, 0, 240, 96), value="text", font_size=DESIGN_SIZE)
        self.assertEqual(DESIGN_SIZE, area._resolve_fs(None))

    def test_default_path_still_uses_the_scaled_font(self):
        theme = _theme()
        area = TextAreaControl("ta2", Rect(0, 0, 240, 96), value="text")
        view = theme.scaled(0.5)
        self.assertEqual(view.fonts.scaled_size(1.0), area._resolve_fs(view))


if __name__ == "__main__":
    unittest.main()
