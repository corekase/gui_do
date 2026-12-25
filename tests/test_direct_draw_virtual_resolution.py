"""Stage 6: direct-drawing features resolve through the virtual resolution.

Moving-shapes sprites rebuild physical-sized at bind time, motion integrates
in virtual pixels against virtual screen bounds, and the blit lands through a
VirtualCanvas at 2x physical pixels. The debug overlay resolves its design-px
font size by the display scale.
"""
from __future__ import annotations

import unittest

import pygame

from features.moving_shapes.moving_shapes_backdrop_feature import (
    MovingShapesBackdropFeature,
)
from features.moving_shapes.shape_sprite_state import ShapeSpriteState
from gui_do import DebugOverlay, VirtualResolution


class _ScaledHost:
    """Stub host carrying a virtual-resolution profile and a physical screen."""

    def __init__(self, screen_size: tuple[int, int], reference: tuple[int, int] | None):
        self.screen_rect = pygame.Rect(0, 0, int(screen_size[0]), int(screen_size[1]))
        if reference is None:
            self.virtual_resolution = None  # falls back to identity
        else:
            self.virtual_resolution = VirtualResolution.for_display(screen_size, reference)
        self.app = None


def _circle_shape(radius: int = 10) -> ShapeSpriteState:
    fill = (255, 0, 0, 255)
    border = (0, 0, 0, 255)
    feature = MovingShapesBackdropFeature(total_shapes=0, seed=1)
    sprite = feature._render_sprite(
        0, False, 0.0, radius, fill, border, radius_inset=3, border_width=3
    )
    return ShapeSpriteState(
        radius=radius,
        sprite=sprite,
        center_x=50.0,
        center_y=50.0,
        velocity_x=0.0,
        velocity_y=0.0,
        num_sides=0,
        is_star=False,
        start_deg=0.0,
        fill_color=fill,
        border_color=border,
        border_inset=3,
    )


class TestMovingShapesResolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_bind_runtime_rebuilds_sprites_physical_sized(self):
        feature = MovingShapesBackdropFeature(total_shapes=6, seed=7)
        design_sizes = [shape.sprite.get_width() for shape in feature._shapes]
        host = _ScaledHost((1920, 1080), (960, 540))

        feature.bind_runtime(host)

        for shape, design_size in zip(feature._shapes, design_sizes):
            self.assertEqual(shape.sprite.get_width(), design_size * 2)
            # Radius stays virtual (design); motion space is virtual.
            self.assertLessEqual(shape.radius, 38)

    def test_identity_host_leaves_sprites_untouched(self):
        feature = MovingShapesBackdropFeature(total_shapes=6, seed=7)
        design_sizes = [shape.sprite.get_width() for shape in feature._shapes]
        host = _ScaledHost((960, 540), None)

        feature.bind_runtime(host)

        self.assertEqual([shape.sprite.get_width() for shape in feature._shapes], design_sizes)

    def test_draw_direct_blits_at_scaled_physical_positions(self):
        feature = MovingShapesBackdropFeature(total_shapes=0, seed=1)
        shape = _circle_shape(radius=10)
        feature._shapes = [shape]
        host = _ScaledHost((1920, 1080), (960, 540))
        feature.bind_runtime(host)
        # bind_runtime randomizes positions; pin them after.
        shape.center_x = 50.0
        shape.center_y = 50.0
        surface = pygame.Surface((1920, 1080))
        surface.fill((0, 0, 0))

        feature.draw_direct(host, surface, None)

        # Virtual blit position (40, 40) resolves to physical (80, 80); the
        # physical sprite spans 80..120 with its center at (100, 100).
        self.assertEqual(tuple(surface.get_at((100, 100))[:3]), (255, 0, 0))
        # Outside the sprite stays background.
        self.assertEqual(tuple(surface.get_at((70, 70))[:3]), (0, 0, 0))

    def test_identity_draw_direct_matches_physical_positions(self):
        feature = MovingShapesBackdropFeature(total_shapes=0, seed=1)
        shape = _circle_shape(radius=10)
        feature._shapes = [shape]
        host = _ScaledHost((960, 540), None)
        feature.bind_runtime(host)
        shape.center_x = 50.0
        shape.center_y = 50.0
        surface = pygame.Surface((960, 540))
        surface.fill((0, 0, 0))

        feature.draw_direct(host, surface, None)

        self.assertEqual(tuple(surface.get_at((50, 50))[:3]), (255, 0, 0))
        self.assertEqual(tuple(surface.get_at((30, 30))[:3]), (0, 0, 0))

    def test_bounce_bounds_are_virtual(self):
        feature = MovingShapesBackdropFeature(total_shapes=0, seed=1)
        shape = _circle_shape(radius=10)
        shape.center_x = 955.0
        shape.center_y = 270.0
        shape.velocity_x = 100.0
        shape.velocity_y = 0.0
        feature._shapes = [shape]
        # Physical 1920x1080 against reference 960x540 -> virtual bounds 960x540.
        host = _ScaledHost((1920, 1080), (960, 540))

        feature.on_direct_update(host, 0.1)

        self.assertEqual(shape.center_x, 950.0)  # virtual width - radius
        self.assertLess(shape.velocity_x, 0.0)

    def test_motion_integrates_in_virtual_pixels(self):
        feature = MovingShapesBackdropFeature(total_shapes=0, seed=1)
        shape = _circle_shape(radius=10)
        shape.center_x = 100.0
        shape.center_y = 100.0
        shape.velocity_x = 100.0
        shape.velocity_y = -50.0
        feature._shapes = [shape]
        host = _ScaledHost((1920, 1080), (960, 540))

        feature.on_direct_update(host, 0.25)

        self.assertAlmostEqual(shape.center_x, 125.0)
        self.assertAlmostEqual(shape.center_y, 87.5)


class _FakeFonts:
    def __init__(self) -> None:
        self.requested_sizes: list[int | None] = []

    def font_instance(self, role, size=None):
        self.requested_sizes.append(size)
        return None


class _FakeTheme:
    def __init__(self) -> None:
        self.fonts = _FakeFonts()


class TestDebugOverlayFontScale(unittest.TestCase):
    def test_default_font_size_is_design_value(self):
        overlay = DebugOverlay()
        theme = _FakeTheme()
        overlay._get_font(theme)
        self.assertEqual(theme.fonts.requested_sizes, [11])

    def test_display_scale_doubles_font_size(self):
        overlay = DebugOverlay(display_scale=2.0)
        theme = _FakeTheme()
        overlay._get_font(theme)
        self.assertEqual(theme.fonts.requested_sizes, [22])


if __name__ == "__main__":
    unittest.main()
