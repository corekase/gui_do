"""Design-metric resolution, tab-strip scaling, and hit-testing space.

Pins S-15 of ``plans/controls-demo-scaling/03-subplan-01-demo-tab-shell.md`` and the
regression that made a zoomed tab bar unclickable: a render-zoomed draw re-places this
control's rect, so the rects it leaves behind describe canvas space while events arrive in
window space. Hit-testing must re-derive the layout for the space the event is in.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.app.view_transform import ViewTransform
from gui_do.controls.chrome.window_control import WindowControl
from gui_do.controls.data.tab_control import _TAB_H, _TAB_PAD_H, TabControl, TabItem
from gui_do.events.gui_event import EventType, GuiEvent
from gui_do.graphics.built_in_factory import BuiltInGraphicsFactory
from gui_do.theme.color_theme import ColorTheme
from gui_do.theme.design_metrics import resolve_design_size

pygame.init()
pygame.display.set_mode((1, 1))  # frame/chrome bitmaps call convert()/convert_alpha()

_TABS = (("input", "Input"), ("display", "Display"), ("chrome", "Chrome"),
         ("composite", "Composite"), ("data_bound", "Data-Bound"))


def _theme() -> ColorTheme:
    theme = ColorTheme()
    theme.register_font_role("body", size=16)
    theme.register_font_role("title", size=14)
    theme.graphics_factory = BuiltInGraphicsFactory(theme, scale=1.0)
    return theme


def _windowed_tabs(zoom: float, window_rect=None, tabs_rect=None):
    """A TabControl inside a real WindowControl drawn at *zoom* (the real path)."""
    window_rect = Rect(200, 120, 1536, 888) if window_rect is None else window_rect
    tabs_rect = Rect(200, 144, 1536, 34) if tabs_rect is None else tabs_rect
    window = WindowControl("w", (window_rect.width, window_rect.height - 24), "W")
    window.rect = Rect(window_rect)
    window.zoom = zoom
    tabs = TabControl("tabs", Rect(tabs_rect), items=[TabItem(key, label) for key, label in _TABS])
    window.add_child(tabs)
    window.draw(pygame.Surface(window.display_rect.size, pygame.SRCALPHA), _theme())
    return window, tabs


def _click_drawn_tab(window, tabs, index: int, zoom: float) -> bool:
    """Click where tab *index* was painted, as a user would (screen -> window space)."""
    drawn = tabs._tab_rects[index]
    screen = (
        drawn.center
        if abs(zoom - 1.0) < 1e-6
        else (window.display_rect.left + drawn.centerx, window.display_rect.top + drawn.centery)
    )
    transform = ViewTransform(zoom=zoom, origin=(window.rect.x, window.rect.y))
    window_point = transform.screen_to_window_point(screen)
    event = GuiEvent(kind=EventType.MOUSE_BUTTON_DOWN, type=0, pos=window_point, button=1)
    return tabs.handle_event(event, app=None, theme=_theme())


class _NullTheme:
    graphics_factory = None


class _FakeFactory:
    scale = 1.0

    @staticmethod
    def resolve_size(pixels: int) -> int:
        return max(1, round(pixels * 0.5))


class _ThemeWithFakeFactory:
    graphics_factory = _FakeFactory()


class TestResolveDesignSize(unittest.TestCase):
    def test_theme_without_factory_returns_design_value(self):
        self.assertEqual(32, resolve_design_size(_NullTheme(), 32))

    def test_factory_applies_its_ratio(self):
        self.assertEqual(16, resolve_design_size(_ThemeWithFakeFactory(), 32))

    def test_scaled_theme_view_applies_the_window_ratio(self):
        theme = _theme()
        self.assertEqual(32, resolve_design_size(theme.scaled(1.0), 32))
        self.assertEqual(16, resolve_design_size(theme.scaled(0.5), 32))
        self.assertEqual(8, resolve_design_size(theme.scaled(0.25), 32))

    def test_minimum_is_applied_after_scaling(self):
        theme = _theme()
        deep = theme.scaled(0.05)
        self.assertEqual(1, resolve_design_size(deep, 12))
        self.assertEqual(4, resolve_design_size(deep, 12, minimum=4))

    def test_zero_sized_factory_answer_falls_back_to_design_value(self):
        class _ZeroFactory:
            @staticmethod
            def resolve_size(pixels: int) -> int:
                return 0

        class _Theme:
            graphics_factory = _ZeroFactory()

        self.assertEqual(12, resolve_design_size(_Theme(), 12))


class TestTabStripScaling(unittest.TestCase):
    def _control(self, width: int = 400, height: int = 34) -> TabControl:
        return TabControl(
            "tabs",
            Rect(0, 0, width, height),
            items=[TabItem(key, label) for key, label in _TABS],
        )

    def test_row_height_is_the_design_height_at_zoom_one(self):
        control = self._control()
        control.draw(pygame.Surface((400, 34)), _theme())
        self.assertEqual(_TAB_H, control._tab_row_height_px)
        self.assertEqual(_TAB_H, control._tab_strip_h())

    def test_row_height_tracks_the_draw_ratio(self):
        theme = _theme()
        for zoom in (0.75, 0.5, 0.35):
            control = self._control(
                width=max(1, round(400 * zoom)), height=max(1, round(34 * zoom))
            )
            control.draw(pygame.Surface((control.rect.width, control.rect.height)), theme.scaled(zoom))
            self.assertEqual(
                max(1, round(_TAB_H * zoom)),
                control._tab_row_height_px,
                f"row height must resolve at zoom {zoom}",
            )

    def test_strip_height_stays_in_window_space_after_a_scaled_draw(self):
        theme = _theme()
        control = self._control(width=200, height=17)
        control.draw(pygame.Surface((200, 17)), theme.scaled(0.5))
        self.assertEqual(max(1, round(_TAB_H * 0.5)), control._tab_row_height_px)
        # The window restores the natural rect once the draw returns.
        control.rect = Rect(0, 0, 400, 34)
        self.assertEqual(
            _TAB_H,
            control._tab_strip_h(),
            "the strip height quoted to event dispatch must stay window-space",
        )

    def test_strip_never_exceeds_the_control_rect(self):
        theme = _theme()
        control = self._control(width=60, height=34)
        control.draw(pygame.Surface((control.rect.width, control.rect.height)), theme.scaled(0.35))
        self.assertLessEqual(control._tab_strip_h(), control.rect.height)

    def test_drawn_tab_rects_stay_inside_the_control_at_every_ratio(self):
        theme = _theme()
        for zoom in (1.0, 0.75, 0.5, 0.35):
            control = self._control(
                width=max(1, round(400 * zoom)), height=max(1, round(34 * zoom))
            )
            control.draw(pygame.Surface((control.rect.width, control.rect.height)), theme.scaled(zoom))
            for tab_rect in control._tab_rects:
                self.assertTrue(
                    control.rect.contains(tab_rect),
                    f"tab {tab_rect} escapes {control.rect} at zoom {zoom}",
                )
                self.assertEqual(max(1, round(_TAB_H * zoom)), tab_rect.height)

    def test_metrics_scale_row_height_and_padding(self):
        theme = _theme()
        control = self._control()
        control.draw(pygame.Surface((400, 34)), theme.scaled(0.5))
        row_h, pad_h = control._tab_metrics(theme.scaled(0.5))
        self.assertEqual(max(1, round(_TAB_H * 0.5)), row_h)
        self.assertEqual(max(1, round(_TAB_PAD_H * 0.5)), pad_h)

    def test_two_scaled_draws_are_stable(self):
        theme = _theme()
        control = self._control(width=200, height=17)
        surface = pygame.Surface((200, 17))
        control.draw(surface, theme.scaled(0.5))
        first = [Rect(rect) for rect in control._tab_rects]
        control.draw(surface, theme.scaled(0.5))
        self.assertEqual(first, control._tab_rects)
        self.assertEqual(Rect(0, 0, 200, 17), control.rect)


class TestTabDeepZoom(unittest.TestCase):
    """PD-3 verification: the strip resolves at 0.25/0.35 and stays hit-testable."""

    def test_strip_resolves_at_deep_zoom(self):
        theme = _theme()
        for zoom in (0.35, 0.25):
            control = TabControl(
                "tabs", Rect(0, 0, round(1536 * zoom), max(1, round(34 * zoom))),
                items=[TabItem(key, label) for key, label in _TABS],
            )
            control.draw(pygame.Surface(control.rect.size, pygame.SRCALPHA), theme.scaled(zoom))
            self.assertEqual(max(1, round(_TAB_H * zoom)), control._tab_row_height_px)
            self.assertLessEqual(control._tab_strip_h(), control.rect.height)
            for tab_rect in control._tab_rects:
                self.assertTrue(control.rect.contains(tab_rect))

    def test_click_after_a_deep_zoom_draw_selects_the_tab(self):
        window, tabs = _windowed_tabs(0.25)
        self.assertTrue(_click_drawn_tab(window, tabs, 1, 0.25))
        self.assertEqual(_TABS[1][0], tabs.selected_key)


class TestTabHitTestingSpace(unittest.TestCase):
    """A click must select the tab that was painted, at any render ratio."""

    ZOOMS = (1.0, 0.85, 0.75, 0.5, 0.3587)

    def test_every_drawn_tab_selects_itself_at_every_ratio(self):
        for zoom in self.ZOOMS:
            window, tabs = _windowed_tabs(zoom)
            for index, (key, _label) in enumerate(_TABS):
                tabs.select(_TABS[0][0])
                handled = _click_drawn_tab(window, tabs, index, zoom)
                self.assertTrue(handled, f"click on {key} not consumed at zoom {zoom}")
                self.assertEqual(
                    key,
                    tabs.selected_key,
                    f"clicking the drawn {key} tab selected {tabs.selected_key} at zoom {zoom}",
                )

    def test_rightmost_tab_selects_itself_at_a_deep_zoom(self):
        zoom = 0.3587
        window, tabs = _windowed_tabs(zoom)
        self.assertTrue(_click_drawn_tab(window, tabs, len(_TABS) - 1, zoom))
        self.assertEqual(_TABS[-1][0], tabs.selected_key)

    def test_click_below_the_strip_is_not_consumed(self):
        zoom = 0.5
        window, tabs = _windowed_tabs(zoom)
        strip_bottom = window.display_rect.top + tabs._tab_drawn_rect.top + tabs._tab_row_height_px + 4
        point = (window.display_rect.left + 10, strip_bottom)
        transform = ViewTransform(zoom=zoom, origin=(window.rect.x, window.rect.y))
        window_point = transform.screen_to_window_point(point)
        event = GuiEvent(kind=EventType.MOUSE_BUTTON_DOWN, type=0, pos=window_point, button=1)
        self.assertFalse(tabs.handle_event(event, app=None, theme=_theme()))

    def test_window_space_fallback_without_a_window(self):
        control = TabControl(
            "tabs", Rect(0, 0, 400, 34), items=[TabItem(key, label) for key, label in _TABS]
        )
        rects, strip_rect, point = control._hit_geometry((5, 5))
        self.assertEqual((5, 5), point)
        self.assertTrue(strip_rect.collidepoint(point))
        self.assertTrue(rects[0].collidepoint(point))


class TestScaledFontFacade(unittest.TestCase):
    """The scaled font view must apply its ratio exactly once."""

    def test_resolved_size_is_not_scaled_again(self):
        theme = _theme()
        for zoom in (0.75, 0.5, 0.35):
            view = theme.scaled(zoom)
            resolved = view.fonts.scaled_size(1.0)
            self.assertEqual(
                resolved,
                view.fonts.font_instance("body", size=resolved).point_size,
                f"an already-resolved size was scaled twice at zoom {zoom}",
            )

    def test_text_width_tracks_the_ratio(self):
        theme = _theme()
        base_width = theme.fonts.font_instance("body", size=16).text_size("Display")[0]
        for zoom in (0.75, 0.5):
            view = theme.scaled(zoom)
            width = view.fonts.font_instance(
                "body", size=view.fonts.scaled_size(1.0)
            ).text_size("Display")[0]
            self.assertLess(
                abs(width / base_width - zoom), 0.08, f"text ratio off at zoom {zoom}"
            )


if __name__ == "__main__":
    unittest.main()
