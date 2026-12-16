"""The chrome tab inside a render-zoomed window (stage 5).

Chrome controls are written for window/scene chrome, so each one is hosted and then
*probed*: build, draw at a ratio below 1, and route input where the control supports
it. What works and what degrades is recorded in the stage log rather than assumed.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from features.controls_demo.controls_demo_chrome_page import ChromePage
from gui_do.events.gui_event import EventType
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))

PAGE_RECT = Rect(0, 0, 1536, 822)
ZOOMS = (1.0, 0.5, 0.35)


def _page() -> ChromePage:
    return ChromePage(PAGE_RECT, caption="Chrome")


def _windowed_page(zoom: float) -> tuple[object, ChromePage]:
    page = _page()
    window = probe.make_window(zoom, size=(1536, 900))
    window.add_child(page.panel)
    page.panel.set_rect(
        Rect(window.rect.left + 20, window.rect.top + 30, PAGE_RECT.width, PAGE_RECT.height)
    )
    page.layout(page.panel.rect)
    probe.draw(window, probe.theme())
    return window, page


def _draw_and_locate(window, control, theme) -> tuple[pygame.Surface, Rect]:
    """Draw once and return (surface, the control's painted rect in screen space)."""
    box: dict[str, Rect] = {}
    original = control.draw

    def recording(surface, theme_):
        box["rect"] = Rect(control.rect)
        original(surface, theme_)

    control.draw = recording
    try:
        surface = probe.draw(window, theme)
    finally:
        control.draw = original
    drawn = box["rect"]
    band = Rect(
        window.display_rect.left + drawn.left,
        window.display_rect.top + drawn.top,
        drawn.width,
        drawn.height,
    )
    return surface, band


def _press(window, control, screen_point, zoom, theme, app=None) -> bool:
    point = probe.window_point_for(window, screen_point, zoom)
    event = probe.event(
        EventType.MOUSE_BUTTON_DOWN, point,
        view_zoom=window.zoom, view_origin=(window.rect.x, window.rect.y),
    )
    return bool(control.handle_event(event, app, theme))


class TestChromePageHosting(unittest.TestCase):
    def test_page_hosts_every_chrome_control(self):
        page = _page()
        ids = sorted(control.control_id for control in page.controls())
        expected = [
            "demo_chrome_inspector",
            "demo_chrome_menu_strip",
            "demo_chrome_notification_panel",
            "demo_chrome_status_bar",
            "demo_chrome_task_panel",
            "demo_chrome_toolbar",
        ]
        self.assertEqual(expected, ids)

    def test_every_control_sits_inside_the_page(self):
        for rect_size in ((1536, 822), (1536, 500), (800, 558)):
            page = ChromePage(Rect(0, 0, *rect_size), caption="Chrome")
            page_area = page.panel.rect
            for control in page.controls():
                self.assertTrue(
                    page_area.contains(control.rect),
                    f"{control.control_id} {tuple(control.rect)} escapes page {tuple(page_area)}",
                )
                for caption in page.captions():
                    self.assertTrue(page_area.contains(caption.rect))

    def test_every_control_gets_a_usable_rect(self):
        page = _page()
        for control in page.controls():
            self.assertGreater(control.rect.width, 8, f"{control.control_id} has no width")
            self.assertGreater(control.rect.height, 8, f"{control.control_id} has no height")


class TestChromePageAtZoom(unittest.TestCase):
    def test_every_zoom_draws_without_raising(self):
        for zoom in ZOOMS:
            window, _page = _windowed_page(zoom)
            surface = probe.draw(window, probe.theme())
            self.assertGreater(probe.painted_pixels(surface), 0, f"nothing painted at zoom {zoom}")

    def test_each_control_paints_its_own_band(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            for control in page.controls():
                surface, band = _draw_and_locate(window, control, theme)
                self.assertGreater(
                    probe.painted_pixels(surface, band), 0,
                    f"{control.control_id} painted nothing at zoom {zoom}",
                )

    def test_status_bar_tick_reaches_the_control(self):
        _window, page = _windowed_page(0.5)
        before = [slot.text for slot in page.status_bar._slots]
        page.update(1 / 60)
        page.update(1 / 60)
        after = [slot.text for slot in page.status_bar._slots]
        self.assertNotEqual(before, after, "the page tick never reached the status bar")


class TestChromeInteractionsAtZoom(unittest.TestCase):
    def test_toolbar_click_reaches_the_control(self):
        for zoom in (0.5, 0.35):
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            _surface, _band = _draw_and_locate(window, page.toolbar, theme)
            hit = Rect(page.toolbar._hit_rects[1])
            screen = (window.display_rect.left + hit.centerx, window.display_rect.top + hit.centery)
            point = probe.window_point_for(window, screen, zoom)
            stamp = {"view_zoom": window.zoom, "view_origin": (window.rect.x, window.rect.y)}
            self.assertTrue(
                page.toolbar.handle_event(
                    probe.event(EventType.MOUSE_BUTTON_DOWN, point, **stamp), None, theme
                ),
                f"zoom {zoom}",
            )
            page.toolbar.handle_event(
                probe.event(EventType.MOUSE_BUTTON_UP, point, **stamp), None, theme
            )
            self.assertIn("toolbar Open", page.status.text, f"zoom {zoom}")

    def test_task_panel_keeps_its_child_inside(self):
        page = _page()
        child = page.task_panel.children[0]
        self.assertTrue(page.task_panel.rect.contains(child.rect))


class TestChromeScrollbarsAtZoom(unittest.TestCase):
    """Scrollbars inside the panel controls must latch and drag at every ratio."""

    def _press_and_drag(self, control, window, zoom: float, handle: Rect) -> tuple[bool, int]:
        app = probe.StubApp()
        d = window.display_rect
        screen = (d.left + handle.centerx, d.top + handle.centery) if zoom != 1.0 else handle.center
        app.logical_pointer_pos = screen
        point = probe.window_point_for(window, screen, zoom)
        stamp = {"view_zoom": zoom, "view_origin": (window.rect.x, window.rect.y)}
        pressed = bool(control.handle_event(probe.event(EventType.MOUSE_BUTTON_DOWN, point, **stamp), app, probe.theme()))
        before = self._scroll_value(control)
        app.logical_pointer_pos = (screen[0], screen[1] + 25)
        control.handle_event(probe.event(EventType.MOUSE_MOTION, (0, 0), **stamp), app, probe.theme())
        return pressed, self._scroll_value(control) - before

    @staticmethod
    def _scroll_value(control) -> int:
        return int(getattr(control, "_scroll_offset", 0))

    def test_notification_panel_scrollbar_drags_at_zoom(self):
        for zoom in (1.0, 0.5, 0.35):
            window, page = _windowed_page(zoom)
            panel = page.notification_panel
            _surface, _band = _draw_and_locate(window, panel, probe.theme())
            handle = panel._drawn_handle
            self.assertIsNotNone(handle, f"no scrollbar painted at zoom {zoom}")
            pressed, moved = self._press_and_drag(panel, window, zoom, Rect(handle))
            self.assertTrue(pressed, f"press on the painted thumb missed at zoom {zoom}")
            self.assertNotEqual(0, moved, f"the thumb did not move at zoom {zoom}")

    def test_inspector_scrollbar_drags_at_zoom(self):
        for zoom in (1.0, 0.5, 0.35):
            window, page = _windowed_page(zoom)
            panel = page.inspector
            panel.set_rect(Rect(230, 300, 400, 60))  # short viewport: the bar shows
            _surface, _band = _draw_and_locate(window, panel, probe.theme())
            handle = panel._drawn_handle
            self.assertIsNotNone(handle, f"no scrollbar painted at zoom {zoom}")
            pressed, moved = self._press_and_drag(panel, window, zoom, Rect(handle))
            self.assertTrue(pressed, f"press on the painted thumb missed at zoom {zoom}")
            self.assertNotEqual(0, moved, f"the thumb did not move at zoom {zoom}")

    def test_notification_panel_geometry_scales_with_the_window(self):
        for zoom in (1.0, 0.5, 0.35):
            _window, page = _windowed_page(zoom)
            view = probe.theme().scaled(zoom)
            row_h, _header_h, _pad, bar_w = page.notification_panel._metrics(view)
            self.assertLessEqual(abs(row_h - 60 * zoom), 2, f"row height off at zoom {zoom}")
            self.assertLessEqual(abs(bar_w - 10 * zoom), 1, f"scrollbar width off at zoom {zoom}")

    def test_notification_panel_thumb_reaches_the_end_of_the_bar(self):
        for zoom in (1.0, 0.5, 0.35):
            window, page = _windowed_page(zoom)
            panel = page.notification_panel
            _surface, _band = _draw_and_locate(window, panel, probe.theme())
            handle = panel._drawn_handle
            self.assertIsNotNone(handle, f"no scrollbar painted at zoom {zoom}")

            app = probe.StubApp()
            d = window.display_rect
            screen = (d.left + handle.centerx, d.top + handle.centery) if zoom != 1.0 else handle.center
            app.logical_pointer_pos = screen
            stamp = {"view_zoom": zoom, "view_origin": (window.rect.x, window.rect.y)}
            pressed = panel.handle_event(
                probe.event(EventType.MOUSE_BUTTON_DOWN, probe.window_point_for(window, screen, zoom), **stamp),
                app,
                probe.theme(),
            )
            self.assertTrue(pressed, f"press on the painted thumb missed at zoom {zoom}")

            # drag well past the bottom of the bar
            app.logical_pointer_pos = (screen[0], screen[1] + 400)
            panel.handle_event(probe.event(EventType.MOUSE_MOTION, (0, 0), **stamp), app, probe.theme())

            _surface, _band = _draw_and_locate(window, panel, probe.theme())
            self.assertEqual(
                0,
                panel._drawn_handle.bottom - panel._drawn_list.bottom,
                f"the thumb stopped short of the bar's end at zoom {zoom}",
            )

    def test_inspector_text_scales_with_the_window(self):
        sizes: dict[float, int] = {}
        for zoom in (1.0, 0.5, 0.35):
            window, page = _windowed_page(zoom)
            panel = page.inspector
            panel.set_rect(Rect(230, 300, 400, 60))
            _draw_and_locate(window, panel, probe.theme())
            cached = sorted({key[1] for key in panel._text_cache if key[1] is not None})
            self.assertTrue(cached, f"nothing rendered at zoom {zoom}")
            sizes[zoom] = cached[0]
        self.assertGreater(sizes[1.0], sizes[0.5], "the inspector's text did not shrink at 0.5")
        self.assertGreater(sizes[0.5], sizes[0.35], "the inspector's text did not shrink at 0.35")


class TestMenuStripHitboxesMatchTheScaledLabels(unittest.TestCase):
    """Menu entry boxes are sized from the *scaled* label plus a scaled padding."""

    def test_entry_widths_follow_the_ratio_and_fit_the_bar(self):
        for zoom in ZOOMS:
            theme = probe.theme()
            window, page = _windowed_page(zoom)
            strip = page.menu_strip
            view = theme.scaled(zoom)
            font = view.fonts.font_instance(
                strip._draw_font_role, size=view.fonts.scaled_size(strip._FONT_SCALE)
            )
            box: dict[str, object] = {}
            original = strip.draw

            def recording(surface, theme_, strip=strip, box=box, original=original):
                box["rect"] = Rect(strip.rect)                 # canvas rect
                box["entries"] = strip._entry_rects(theme_)
                box["pad"] = strip._entry_padding_x(theme_)
                original(surface, theme_)

            strip.draw = recording
            try:
                probe.draw(window, theme)
            finally:
                strip.draw = original

            rect = box["rect"]
            entries = box["entries"]
            pad = box["pad"]
            total = sum(entry.width for entry in entries)
            self.assertLessEqual(
                total, rect.width, f"menu entries ({total}px) overflow the bar ({rect.width}px) at zoom {zoom}"
            )
            for entry, entry_rect in zip(strip._entries, entries):
                text_width = font.text_size(entry.label)[0] if hasattr(font, "text_size") else font.size(entry.label)[0]
                self.assertEqual(
                    entry_rect.width,
                    text_width + pad * 2,
                    f"entry '{entry.label}' box does not match its scaled label at zoom {zoom}",
                )
            self.assertLessEqual(pad, 12, f"padding not scaled at zoom {zoom}")


class TestMenuStripTextCacheIsPerSize(unittest.TestCase):
    """A native draw must not leave design-size glyphs to be reused at small scales."""

    def test_scaled_draw_uses_its_own_bitmap(self):
        theme = probe.theme()
        page = _page()
        strip = page.menu_strip
        surface = pygame.Surface((1600, 900))

        strip.draw(surface, theme)
        native = {key[1]: surf.get_height() for key, surf in strip._text_cache.items()}

        strip.draw(surface, theme.scaled(0.35))
        sizes = {key[1] for key in strip._text_cache}
        self.assertEqual(len(sizes), 2, f"one cache entry per rendered size expected, got {sizes}")

        scaled = {
            key[1]: surf.get_height()
            for key, surf in strip._text_cache.items()
            if key[1] not in native
        }
        self.assertTrue(scaled, "the scaled draw added no cache entry of its own")
        for size, height in scaled.items():
            self.assertLess(
                height,
                max(native.values()),
                f"size {size} reused the native bitmap height",
            )


class TestThemeFallbackOnRoutedEvents(unittest.TestCase):
    """A routed event without a theme must not crash a control that resolves its own role.

    The keyboard route (and overlay paths) dispatch with ``theme=None``. A bare
    ``ColorTheme`` carries no font roles, so the menu strip raised "unknown font
    role: 'menu_bar.entry'" — an alt-tab crashed the application.
    """

    def test_routed_key_event_without_theme_uses_the_app_theme(self):
        from gui_do import GuiEvent

        app = probe.StubApp()          # exposes .theme with default/body/title registered
        _window, page = _windowed_page(0.5)
        strip = page.menu_strip
        event = GuiEvent(kind=EventType.KEY_DOWN, type=0, key=pygame.K_RIGHT)
        handled = strip.handle_routed_event(event, app, None)
        self.assertIsInstance(handled, bool)

    def test_missing_role_falls_back_to_a_registered_one(self):
        theme = probe.theme()
        # a role nobody registered still resolves (presentation gap, not a failure)
        font = app_font = theme.fonts.font_instance("menu_bar.entry")
        self.assertIsNotNone(font)
        self.assertEqual(
            theme.fonts.font_instance("body").point_size, app_font.point_size
        )


if __name__ == "__main__":
    unittest.main()
