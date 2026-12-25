"""Tests for resolution-independence scale composition (display_scale channels).

Verifies the display scale is applied exactly once on each channel:
fonts (manager + facades), factories (``factory_for`` composition), and the
scaled theme views used by window zoom.
"""
from __future__ import annotations

import unittest

from gui_do.graphics.built_in_factory import BuiltInGraphicsFactory
from gui_do.theme.color_theme import ColorTheme
from gui_do.theme.design_metrics import resolve_design_size
from gui_do.theme.font_manager import FontManager


def make_theme(display_scale: float = 1.0, default_size: int = 14) -> ColorTheme:
    theme = ColorTheme()
    theme.fonts.register_role("default", size=default_size)
    theme.fonts.register_role("body", size=default_size)
    theme.fonts.register_role("title", size=default_size + 6)
    theme.display_scale = display_scale
    return theme


class TestFontManagerDisplayScale(unittest.TestCase):
    def _manager(self, default_size: int = 14) -> FontManager:
        manager = FontManager()
        manager.register_role("default", size=default_size)
        manager.register_role("body", size=default_size)
        return manager

    def test_default_is_identity(self):
        manager = self._manager()
        self.assertEqual(manager.display_scale, 1.0)
        self.assertEqual(manager.scaled_size(1.0), 14)
        self.assertEqual(manager.font_instance("body").point_size, 14)

    def test_unresolved_sizes_scale(self):
        manager = self._manager()
        manager.display_scale = 2.0
        self.assertEqual(manager.scaled_size(1.0), 28)
        self.assertEqual(manager.font_instance("body").point_size, 28)

    def test_caller_resolved_sizes_pass_through(self):
        manager = self._manager()
        manager.display_scale = 2.0
        # A size already resolved by the caller is not scaled again.
        self.assertEqual(manager.font_instance("body", size=20).point_size, 20)
        self.assertIs(manager.get_font("body", size=20), manager.get_font("body", size=20))

    def test_design_floor_applied_before_display_scale(self):
        manager = self._manager()
        manager.display_scale = 0.5
        # design = max(8, round(14 * 0.25)) = 8; physical = round(8 * 0.5) = 4
        self.assertEqual(manager.scaled_size(0.25), 4)

    def test_render_text_height_scales(self):
        manager = self._manager()
        small = manager.render_text("Ag", (255, 255, 255), role_name="body")
        manager.display_scale = 2.0
        large = manager.render_text("Ag", (255, 255, 255), role_name="body")
        self.assertGreater(large.get_height(), small.get_height())


class TestColorThemeDisplayScale(unittest.TestCase):
    def test_property_delegates_to_font_manager_and_clamps(self):
        theme = ColorTheme()
        self.assertEqual(theme.display_scale, 1.0)
        theme.display_scale = 2.0
        self.assertEqual(theme.fonts.display_scale, 2.0)
        theme.display_scale = 0.0
        self.assertEqual(theme.display_scale, 0.05)

    def test_factory_for_identity_returns_assigned(self):
        theme = make_theme()
        assigned = BuiltInGraphicsFactory(theme)
        theme.graphics_factory = assigned
        self.assertIs(theme.factory_for(1.0), assigned)

    def test_factory_composes_display_and_ratio(self):
        theme = make_theme(display_scale=2.0)
        assigned = BuiltInGraphicsFactory(theme, scale=2.0)
        theme.graphics_factory = assigned
        self.assertIs(theme.factory_for(1.0), assigned)
        half = theme.factory_for(0.5)
        self.assertEqual(half.scale, 1.0)  # 2.0 display * 0.5 zoom
        double = theme.factory_for(2.0)
        self.assertEqual(double.scale, 4.0)  # 2.0 display * 2.0 zoom

    def test_factory_for_unchanged_at_display_one(self):
        theme = make_theme()
        half = theme.factory_for(0.5)
        self.assertEqual(half.scale, 0.5)
        self.assertIs(theme.factory_for(0.5), half)  # cached per effective scale

    def test_fonts_for_facade_composes_once(self):
        theme = make_theme(display_scale=2.0)
        facade = theme.fonts_for(0.5)
        # Unresolved: manager applies display (28), facade applies zoom (0.5) -> 14.
        self.assertEqual(facade.font_instance("body").point_size, 14)
        # scaled_size: design(14 * 1.0) * zoom(0.5) * display(2.0) = 14.
        self.assertEqual(facade.scaled_size(1.0), 14)
        # Caller-resolved size passes through.
        self.assertEqual(facade.font_instance("body", size=30).point_size, 30)

    def test_scaled_view_composes_display_and_window_zoom(self):
        theme = make_theme(display_scale=2.0)
        assigned = BuiltInGraphicsFactory(theme, scale=2.0)
        theme.graphics_factory = assigned
        view = theme.scaled(0.5)
        self.assertEqual(view.graphics_factory.scale, 1.0)
        self.assertEqual(view.fonts.font_instance("body").point_size, 14)
        self.assertEqual(view.fonts.scaled_size(1.0), 14)

    def test_resolve_design_size_uses_display_scale(self):
        theme = make_theme(display_scale=2.0)
        theme.graphics_factory = BuiltInGraphicsFactory(theme, scale=2.0)
        self.assertEqual(resolve_design_size(theme, 28), 56)
        self.assertEqual(resolve_design_size(theme, 14), 28)


class TestFactoryFontComposition(unittest.TestCase):
    def test_factory_fonts_render_at_effective_scale(self):
        theme = make_theme(display_scale=2.0)
        # Effective scale 4.0 (display 2 * zoom 2): glyphs at 14 * 4 = 56.
        factory = BuiltInGraphicsFactory(theme, scale=4.0)
        self.assertEqual(factory.fonts.font_instance("body").point_size, 56)

    def test_factory_fonts_at_display_only(self):
        theme = make_theme(display_scale=2.0)
        # Effective scale 2.0 (display 2 * zoom 1): glyphs at 14 * 2 = 28.
        factory = BuiltInGraphicsFactory(theme, scale=2.0)
        self.assertEqual(factory.fonts.font_instance("body").point_size, 28)

    def test_factory_identity_unchanged(self):
        theme = make_theme()
        factory = BuiltInGraphicsFactory(theme)
        self.assertEqual(factory.fonts.font_instance("body").point_size, 14)

    def test_factory_render_text_scales(self):
        theme = make_theme(display_scale=2.0)
        base = BuiltInGraphicsFactory(make_theme(), scale=1.0)
        scaled = BuiltInGraphicsFactory(theme, scale=2.0)
        base_text = base.render_text("Ag", role_name="body")
        scaled_text = scaled.render_text("Ag", role_name="body")
        self.assertGreater(scaled_text.get_height(), base_text.get_height())


if __name__ == "__main__":
    unittest.main()
