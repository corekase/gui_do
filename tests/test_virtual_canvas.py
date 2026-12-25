"""Tests for gui_do.graphics.virtual_canvas."""
from __future__ import annotations

import unittest

import pygame

from gui_do.app.virtual_resolution import AspectPolicy, VirtualResolution
from gui_do.graphics.virtual_canvas import VirtualCanvas

RED = (255, 0, 0)
BLUE = (0, 0, 255)
GREEN = (0, 255, 0)


def make_canvas(display=(3840, 2160), reference=(1920, 1080), color=(0, 0, 0)):
    surface = pygame.Surface(display)
    surface.fill(color)
    return VirtualCanvas(surface, VirtualResolution.for_display(display, reference))


class TestIdentity(unittest.TestCase):
    def test_identity_canvas_matches_raw_pygame_pixel_for_pixel(self):
        vr = VirtualResolution.for_display((800, 600))
        canvas = VirtualCanvas(pygame.Surface((800, 600)), vr)
        raw = pygame.Surface((800, 600))
        raw.fill((0, 0, 0))

        canvas.rectf(RED, pygame.Rect(10, 20, 100, 50))
        pygame.draw.rect(raw, RED, pygame.Rect(10, 20, 100, 50), 0)
        canvas.rect(BLUE, pygame.Rect(10, 20, 100, 50), width=2)
        pygame.draw.rect(raw, BLUE, pygame.Rect(10, 20, 100, 50), 2)
        canvas.line(GREEN, (0, 0), (50, 50), width=3)
        pygame.draw.line(raw, GREEN, (0, 0), (50, 50), 3)
        canvas.circle(RED, (100, 100), 20, width=0)
        pygame.draw.circle(raw, RED, (100, 100), 20, 0)

        self.assertTrue(canvas.is_identity)
        self.assertEqual(_pixels(canvas.surface), _pixels(raw))

    def test_identity_passthrough_blit_and_clip(self):
        vr = VirtualResolution.for_display((200, 200))
        canvas = VirtualCanvas(pygame.Surface((200, 200)), vr)
        source = pygame.Surface((20, 10))
        source.fill(RED)
        canvas.blit(source, (30, 40))
        self.assertEqual(canvas.surface.get_at((30, 40))[:3], RED)
        canvas.set_clip(pygame.Rect(0, 0, 10, 10))
        self.assertEqual(canvas.get_clip(), pygame.Rect(0, 0, 10, 10))
        canvas.set_clip(None)
        # pygame reports the full surface when unclipped; pygame-ce may report None.
        cleared = canvas.get_clip()
        self.assertTrue(cleared is None or cleared == pygame.Rect(0, 0, 200, 200))

    def test_identity_flood_fill_passthrough(self):
        vr = VirtualResolution.for_display((200, 200))
        canvas = VirtualCanvas(pygame.Surface((200, 200)), vr)
        canvas.surface.fill((0, 0, 0))
        canvas.flood_fill(RED, (10, 10))
        self.assertEqual(canvas.surface.get_at((10, 10))[:3], RED)
        self.assertEqual(canvas.surface.get_at((199, 199))[:3], RED)


class TestDrawPrimitiveCoverage(unittest.TestCase):
    def test_every_pygame_draw_primitive_has_canvas_counterpart(self):
        """Coverage parity: every primitive the running pygame build exposes
        in ``pygame.draw`` has a ``VirtualCanvas`` method (the filled variants
        pygame-ce adds are covered too, via width=0 fallback where absent)."""
        exposed = {
            name
            for name in dir(pygame.draw)
            if not name.startswith("_") and callable(getattr(pygame.draw, name))
        }
        canvas_api = {name for name in dir(VirtualCanvas) if not name.startswith("_")}
        required = exposed | {"rectf", "circlef", "ellipsef", "polygonf"}
        self.assertEqual(required - canvas_api, set())


class TestScaledDrawing(unittest.TestCase):
    def setUp(self):
        self.canvas = make_canvas()

    def test_rectf_lands_at_double_physical_coords(self):
        self.canvas.rectf(RED, pygame.Rect(10, 10, 100, 50))
        surface = self.canvas.surface
        self.assertEqual(surface.get_at((20, 20))[:3], RED)
        self.assertEqual(surface.get_at((219, 119))[:3], RED)
        self.assertEqual(surface.get_at((220, 120))[:3], (0, 0, 0))  # just outside
        self.assertEqual(surface.get_at((19, 20))[:3], (0, 0, 0))  # just before

    def test_rect_outline_width_scales(self):
        self.canvas.rect(BLUE, pygame.Rect(0, 0, 100, 100), width=2)
        surface = self.canvas.surface
        # width 2 virtual -> 4 physical: columns 0..3 painted, column 4 not.
        self.assertEqual(surface.get_at((0, 50))[:3], BLUE)
        self.assertEqual(surface.get_at((3, 50))[:3], BLUE)
        self.assertEqual(surface.get_at((4, 50))[:3], (0, 0, 0))

    def test_line_endpoints_scale(self):
        self.canvas.line(GREEN, (0, 0), (100, 0), width=1)
        surface = self.canvas.surface
        self.assertEqual(surface.get_at((0, 0))[:3], GREEN)
        self.assertEqual(surface.get_at((199, 0))[:3], GREEN)
        self.assertEqual(surface.get_at((201, 0))[:3], (0, 0, 0))

    def test_circle_center_and_radius_scale(self):
        self.canvas.circlef(RED, (50, 50), 10)
        surface = self.canvas.surface
        self.assertEqual(surface.get_at((100, 100))[:3], RED)  # center
        self.assertEqual(surface.get_at((115, 100))[:3], RED)  # inside (radius 20 physical)
        self.assertEqual(surface.get_at((125, 100))[:3], (0, 0, 0))  # outside

    def test_blit_dest_scales_source_stays_physical(self):
        source = pygame.Surface((40, 20))  # already physical (factory output)
        source.fill(BLUE)
        self.canvas.blit(source, (10, 10))
        surface = self.canvas.surface
        self.assertEqual(surface.get_at((20, 20))[:3], BLUE)
        self.assertEqual(surface.get_at((59, 39))[:3], BLUE)  # 20+40-1, 20+20-1
        self.assertEqual(surface.get_at((60, 40))[:3], (0, 0, 0))

    def test_fill_with_virtual_rect(self):
        self.canvas.fill(GREEN, pygame.Rect(0, 0, 50, 50))
        surface = self.canvas.surface
        self.assertEqual(surface.get_at((99, 99))[:3], GREEN)
        self.assertEqual(surface.get_at((100, 100))[:3], (0, 0, 0))

    def test_fill_whole_surface(self):
        self.canvas.fill(GREEN)
        self.assertEqual(self.canvas.surface.get_at((3839, 2159))[:3], GREEN)

    def test_clip_projects_to_physical(self):
        self.canvas.set_clip(pygame.Rect(10, 10, 50, 50))
        self.assertEqual(self.canvas.get_clip(), pygame.Rect(10, 10, 50, 50))
        # Draw across the whole canvas; only the clipped (physical 20,20..120,120)
        # region receives pixels.
        self.canvas.rectf(RED, pygame.Rect(0, 0, 200, 200))
        surface = self.canvas.surface
        self.assertEqual(surface.get_at((20, 20))[:3], RED)
        self.assertEqual(surface.get_at((119, 119))[:3], RED)
        self.assertEqual(surface.get_at((120, 120))[:3], (0, 0, 0))
        self.assertEqual(surface.get_at((19, 20))[:3], (0, 0, 0))

    def test_polygon_and_lines_scale(self):
        points = [(0, 0), (100, 0), (50, 50)]
        self.canvas.polygonf(GREEN, points)
        surface = self.canvas.surface
        self.assertEqual(surface.get_at((0, 0))[:3], GREEN)
        self.assertEqual(surface.get_at((199, 0))[:3], GREEN)
        self.canvas.lines(BLUE, True, [(0, 100), (200, 100)], width=2)
        self.assertEqual(surface.get_at((0, 200))[:3], BLUE)

    def test_arc_and_ellipse_smoke(self):
        self.canvas.ellipsef(BLUE, pygame.Rect(0, 0, 100, 100))
        surface = self.canvas.surface
        self.assertEqual(surface.get_at((100, 50))[:3], BLUE)  # ellipse center-ish
        self.canvas.arc(GREEN, pygame.Rect(0, 0, 100, 100), 0, 3.14, width=2)
        # arc drawn without error and touched physical pixels
        touched = any(
            surface.get_at((x, y))[:3] == GREEN for x in range(0, 200, 7) for y in range(0, 200, 7)
        )
        self.assertTrue(touched)

    def test_aaline_and_aalines_smoke(self):
        self.canvas.aaline(BLUE, (0, 0), (100, 100), width=2)
        surface = self.canvas.surface
        self.assertTrue(
            any(surface.get_at((x, y))[:3] == BLUE for x in range(0, 200, 3) for y in range(0, 200, 3))
        )
        self.canvas.aalines(GREEN, True, [(0, 60), (60, 60), (60, 98)])
        self.assertTrue(
            any(surface.get_at((x, y))[:3] == GREEN for x in range(0, 200, 3) for y in range(0, 200, 3))
        )

    def test_flood_fill_resolves_virtual_start_point(self):
        surface = pygame.Surface((3840, 2160))
        surface.fill((0, 0, 0))
        canvas = VirtualCanvas(surface, VirtualResolution.for_display((3840, 2160), (1920, 1080)))
        canvas.flood_fill(RED, (10, 10))
        self.assertEqual(surface.get_at((20, 20))[:3], RED)  # virtual (10,10) start
        self.assertEqual(surface.get_at((3839, 2159))[:3], RED)  # whole region filled
        # A different-colour region blocks the fill.
        surface.fill(BLUE, pygame.Rect(3000, 1500, 100, 100))
        canvas.flood_fill(GREEN, (10, 10))
        self.assertEqual(surface.get_at((20, 20))[:3], GREEN)
        self.assertEqual(surface.get_at((3050, 1550))[:3], BLUE)  # not crossed

    def test_sizes_and_resolution_accessors(self):
        surface = pygame.Surface((3840, 2160))
        canvas = VirtualCanvas(surface, VirtualResolution.for_display((3840, 2160), (1920, 1080)))
        self.assertIs(canvas.surface, surface)
        self.assertEqual(canvas.get_size(), (3840, 2160))
        self.assertEqual(canvas.virtual_size, (1920, 1080))
        self.assertEqual(canvas.scale_factor, 2.0)
        self.assertEqual(canvas.resolve(14), 28)
        self.assertIsInstance(canvas.resolution, VirtualResolution)


class TestLetterboxOffset(unittest.TestCase):
    def _fit_canvas(self, display=(2560, 1080), reference=(1920, 1080)):
        surface = pygame.Surface(display)
        surface.fill((0, 0, 0))
        vr = VirtualResolution.for_display(display, reference, AspectPolicy.FIT)
        return VirtualCanvas(surface, vr)

    def test_draw_at_virtual_origin_lands_at_offset(self):
        canvas = self._fit_canvas()
        canvas.rectf(RED, pygame.Rect(0, 0, 100, 100))
        surface = canvas.surface
        self.assertEqual(surface.get_at((320, 0))[:3], RED)  # offset x = 320
        self.assertEqual(surface.get_at((319, 0))[:3], (0, 0, 0))

    def test_physical_to_virtual_maps_back(self):
        canvas = self._fit_canvas()
        self.assertEqual(canvas.to_physical_point((0, 0)), (320, 0))
        self.assertEqual(canvas.resolution.physical_to_virtual_point((320, 0)), (0, 0))

    def test_expand_canvas_fills_display_without_offset(self):
        # Default EXPAND: the same geometry extends the virtual canvas
        # instead of letterboxing it.
        surface = pygame.Surface((2560, 1080))
        surface.fill((0, 0, 0))
        canvas = VirtualCanvas(surface, VirtualResolution.for_display((2560, 1080), (1920, 1080)))
        canvas.rectf(RED, pygame.Rect(0, 0, 100, 100))
        self.assertEqual(canvas.surface.get_at((0, 0))[:3], RED)
        self.assertEqual(canvas.to_physical_point((0, 0)), (0, 0))
        self.assertEqual(canvas.virtual_size, (2560, 1080))


def _pixels(surface):
    """Flat pixel bytes for comparison (stable across pygame/pygame-ce)."""
    import io

    stream = io.BytesIO()
    pygame.image.save(surface, stream)
    return stream.getvalue()


if __name__ == "__main__":
    unittest.main()
