"""Render-zoom animation fast path and bitmap-cache correctness.

The tiler marks windows that are tweening their scale; those windows are drawn
from a canvas rendered at the tween's starting scale and smoothscaled per frame,
and button style backdrops are cached per size/state rather than flood-filled per
label. These tests pin the observable behavior of both optimizations.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect, Surface

from gui_do import GuiApplication
from gui_do.controls.chrome.window_control import WindowControl
from gui_do.graphics.built_in_factory import BuiltInGraphicsFactory
from gui_do.graphics.frame_quality import (
    begin_animation_frame,
    reset_animation_quality,
    set_animation_quality,
)


def setUpModule() -> None:
    """Pygame requires a video mode before ``convert_alpha`` in these tests."""
    pygame.display.init()
    if pygame.display.get_surface() is None:
        pygame.display.set_mode((1, 1))


def _alpha_bytes(surface: Surface) -> bytes:
    return pygame.image.tobytes(surface, "RGBA")


def _themed_app(size: tuple[int, int]) -> GuiApplication:
    """Plain app with the font roles window chrome and buttons resolve."""
    app = GuiApplication(pygame.Surface(size))
    for role in ("title", "body"):
        app.register_font_role(role, size=14)
    return app


class TestScanlineFloodFill(unittest.TestCase):
    def test_scanline_fill_matches_reference_bfs(self):
        def build() -> Surface:
            surface = Surface((46, 26), pygame.SRCALPHA).convert_alpha()
            pygame.draw.rect(surface, (0, 0, 0, 255), Rect(0, 0, 46, 26), 1)
            return surface

        filled = build()
        expected = build()
        factory = BuiltInGraphicsFactory.__new__(BuiltInGraphicsFactory)
        factory._flood_fill(filled, (20, 12), (0, 150, 150))

        # Reference: ordinary 4-connected BFS fill.
        pixels = pygame.PixelArray(expected)
        new_colour = expected.map_rgb((0, 150, 150))
        old_colour = pixels[(20, 12)]
        queue = [(20, 12)]
        width, height = expected.get_size()
        while queue:
            x, y = queue.pop(0)
            if pixels[x, y] != old_colour:
                continue
            pixels[x, y] = new_colour
            if x > 0:
                queue.append((x - 1, y))
            if x < width - 1:
                queue.append((x + 1, y))
            if y > 0:
                queue.append((x, y - 1))
            if y < height - 1:
                queue.append((x, y + 1))
        del pixels

        self.assertEqual(_alpha_bytes(filled), _alpha_bytes(expected))


class TestButtonBackdropCache(unittest.TestCase):
    def test_same_size_buttons_reuse_one_state_backdrop(self):
        app = _themed_app((640, 480))
        factory = getattr(app.theme, "graphics_factory")
        factory._state_bitmap_cache.clear()
        rect = Rect(0, 0, 120, 30)

        first = factory.build_interactive_visuals("round", "Alpha", rect)
        cached_after_first = len(factory._state_bitmap_cache)
        self.assertEqual(cached_after_first, 3, "idle/hover/armed backdrops")

        second = factory.build_interactive_visuals("round", "Beta", rect)
        self.assertEqual(
            len(factory._state_bitmap_cache),
            cached_after_first,
            "a second label at the same size must not rebuild the backdrops",
        )
        self.assertNotEqual(first.idle, second.idle)
        self.assertEqual(first.idle.get_size(), second.idle.get_size())
        self.assertEqual(first.idle.get_at((10, 15)), second.idle.get_at((10, 15)))


class TestBufferedZoomDraw(unittest.TestCase):
    def setUp(self) -> None:
        reset_animation_quality()

    def tearDown(self) -> None:
        reset_animation_quality()

    def test_animation_renders_at_start_scale_then_warms_to_target(self):
        app, window, surface = _build_surface()
        window.zoom = 0.5
        window.draw(surface, app.theme)  # warm the 0.5 visuals

        rendered: list[float] = []
        original = window._render_zoomed_canvas

        def spy(theme, render_zoom):
            rendered.append(float(render_zoom))
            return original(theme, render_zoom)

        window._render_zoomed_canvas = spy
        window._window_zoom_animating = True
        window._window_zoom_animation_reference = 0.5
        window._window_zoom_animation_target = 1.0
        window._window_zoom_warm_at = 0.9

        window.zoom = 0.6
        window.draw(surface, app.theme)
        self.assertTrue(window._should_use_buffered_zoom())
        self.assertAlmostEqual(rendered[-1], 0.5, places=6)

        # Near the target the reference flips, so the settle frame hits warm caches.
        window.zoom = 0.97
        window.draw(surface, app.theme)
        self.assertAlmostEqual(window._window_zoom_animation_reference, 1.0, places=6)
        self.assertAlmostEqual(rendered[-1], 1.0, places=6)

        # Something was actually painted inside the animated display rect.
        pixel = window.display_rect.center
        self.assertGreater(surface.get_at(pixel).a, 0)

        window._window_zoom_animating = False
        self.assertFalse(window._should_use_buffered_zoom())

    def test_balanced_quality_skips_content_redraw_but_keeps_scaling(self):
        app, window, surface = _build_surface()
        window.zoom = 0.5
        window.draw(surface, app.theme)

        rendered: list[float] = []
        original = window._render_zoomed_canvas

        def spy(theme, render_zoom):
            rendered.append(float(render_zoom))
            return original(theme, render_zoom)

        window._render_zoomed_canvas = spy
        window._window_zoom_animating = True
        window._window_zoom_animation_reference = 0.5
        window._window_zoom_animation_target = 1.0
        window._window_zoom_warm_at = 2.0
        window.zoom = 0.6
        set_animation_quality("balanced")

        begin_animation_frame()
        window.draw(surface, app.theme)
        first_count = len(rendered)
        self.assertGreater(first_count, 0)
        # Same frame bucket: the buffered canvas is reused, not re-rasterised.
        window.draw(surface, app.theme)
        self.assertEqual(first_count, len(rendered))

        begin_animation_frame()
        begin_animation_frame()
        window.draw(surface, app.theme)
        self.assertEqual(first_count + 1, len(rendered))
        self.assertGreater(surface.get_at(window.display_rect.center).a, 0)

    def test_balanced_quality_holds_the_settle_canvas_after_reference_switch(self):
        app, window, surface = _build_surface()
        window.zoom = 0.5
        window.draw(surface, app.theme)

        rendered: list[float] = []
        original = window._render_zoomed_canvas

        def spy(theme, render_zoom):
            rendered.append(float(render_zoom))
            return original(theme, render_zoom)

        window._render_zoomed_canvas = spy
        window._window_zoom_animating = True
        window._window_zoom_animation_reference = 0.5
        window._window_zoom_animation_target = 1.0
        window._window_zoom_warm_at = 0.0
        window.zoom = 0.6
        set_animation_quality("balanced")

        begin_animation_frame()
        window.draw(surface, app.theme)
        first_count = len(rendered)
        self.assertEqual(first_count, 1)
        self.assertAlmostEqual(window._window_zoom_animation_reference, 1.0, places=6)

        # The settle reference is held: scale updates come from the cached
        # high-resolution canvas, not a per-frame high-resolution redraw.
        for _ in range(3):
            begin_animation_frame()
            begin_animation_frame()
            window.zoom = min(1.0, window.zoom + 0.1)
            window.draw(surface, app.theme)
        self.assertEqual(first_count, len(rendered))

    def test_low_quality_renders_the_animation_buffer_at_reduced_scale(self):
        app, window, surface = _build_surface()
        window.zoom = 0.5
        window.draw(surface, app.theme)

        rendered: list[float] = []
        original = window._render_zoomed_canvas

        def spy(theme, render_zoom):
            rendered.append(float(render_zoom))
            return original(theme, render_zoom)

        window._render_zoomed_canvas = spy
        window._window_zoom_animating = True
        window._window_zoom_animation_reference = 0.5
        window._window_zoom_animation_target = 1.0
        window._window_zoom_warm_at = 2.0
        window.zoom = 0.6
        set_animation_quality("low")

        begin_animation_frame()
        window.draw(surface, app.theme)
        self.assertAlmostEqual(rendered[-1], 0.5 * 0.7, places=6)

    def test_buffered_animation_scales_the_titlebar_with_the_canvas(self):
        app, window, surface = _build_surface()
        window.zoom = 0.9
        window.draw(surface, app.theme)

        captured: list[int] = []
        original = window._draw_at_native

        def spy(target, theme):
            captured.append(int(window.titlebar_height))
            return original(target, theme)

        window._draw_at_native = spy
        window._window_zoom_animating = True
        window._window_zoom_animation_reference = 0.5
        window._window_zoom_animation_target = 1.0
        window._window_zoom_warm_at = 2.0

        window.draw(surface, app.theme)

        self.assertTrue(captured)
        expected = max(1, round(window.titlebar_height * 0.5))
        self.assertEqual(
            expected,
            captured[-1],
            "buffered frames must scale the actual titlebar with the canvas render zoom",
        )
        self.assertEqual(
            window.rect.width,
            window._chrome_size[0],
            "chrome must be designed at natural width, not the live tween zoom",
        )
        self.assertEqual(
            window.titlebar_height,
            window._chrome_size[1],
            "chrome bar must be designed at the window's actual titlebar height",
        )

    def test_animation_frame_serial_advances(self):
        first = begin_animation_frame()
        second = begin_animation_frame()
        self.assertEqual(first + 1, second)


class TestVisibilityHandoffZoomState(unittest.TestCase):
    def test_show_handoff_settles_zoom_and_clears_tween_state(self):
        app = _themed_app((900, 700))
        window = WindowControl("probe", (360, 240), "Probe")
        window.rect.topleft = (100, 110)
        setattr(
            window,
            "_window_tiling_target_rect",
            Rect(120, 130, window.rect.width, window.rect.height),
        )
        window.zoom = 0.7
        setattr(window, "_window_tiling_animating", True)
        setattr(window, "_window_zoom_animating", True)
        setattr(window, "_window_zoom_animation_reference", 0.7)
        setattr(window, "_window_zoom_animation_target", 0.5)
        setattr(window, "_window_zoom_warm_at", 0.8)
        setattr(window, "_window_tiling_animation_deadline", 123.0)
        controller = window.ensure_visibility_transition_controller()
        controller._target_progress = 1.0
        controller._frozen_tiling_target_center = None
        controller._post_transition_tile_app = None

        controller._finalize_show_handoff_position()

        self.assertEqual(window.zoom, 0.5, "the in-flight size tween must settle on target")
        self.assertFalse(getattr(window, "_window_tiling_animating"))
        self.assertFalse(getattr(window, "_window_zoom_animating"))
        self.assertIsNone(getattr(window, "_window_zoom_animation_reference"))
        self.assertIsNone(getattr(window, "_window_zoom_animation_target"))
        self.assertIsNone(getattr(window, "_window_zoom_warm_at"))
        self.assertIsNone(getattr(window, "_window_tiling_animation_deadline"))
        self.assertEqual(window.rect.topleft, (120, 130))


def _build_surface():
    app = _themed_app((900, 700))
    window = WindowControl("probe", (360, 240), "Probe")
    window.rect.topleft = (30, 30)
    return app, window, pygame.Surface((900, 700))


if __name__ == "__main__":
    unittest.main()
