"""Animated shape backdrop feature for the gui_do demo screen."""

from __future__ import annotations

import math
import random
from typing import ClassVar

import pygame

from gui_do import DirectFeature, VirtualCanvas, VirtualResolution
from gui_do.app.virtual_resolution import virtual_resolution_for

from .moving_shapes_specs import (
    DEMO_BORDER_BASE_COLOUR,
    DEMO_SHAPE_COLOURS,
    MOVING_SHAPES_ALPHA_RANGE,
    MOVING_SHAPES_DEFINITIONS,
    MOVING_SHAPES_RADIUS_RANGE,
    MOVING_SHAPES_SPEED_BASE,
    MOVING_SHAPES_SPEED_VARIANCE,
)
from .shape_sprite_state import ShapeSpriteState


class MovingShapesBackdropFeature(DirectFeature):
    """Render and animate cached random geometric sprites directly on screen.

    Shape geometry, positions and velocities are authored in *virtual*
    (design) pixels; the screen bounds convert through the host's virtual
    resolution, and cached sprites are rebuilt physical-sized at bind time so
    they present crisply at any display resolution.
    """

    HOST_REQUIREMENTS: ClassVar[dict[str, tuple[str, ...]]] = {
        "bind_runtime": ("app", "screen_rect"),
    }

    #: Design-px border stroke width for polygon sprites.
    _POLYGON_BORDER_WIDTH = 3

    def __init__(
        self,
        *,
        total_shapes: int = 48,
        seed: int | None = None,
        scene_name: str | None = None,
        feature_name: str = "moving_shapes_backdrop",
    ) -> None:
        super().__init__(feature_name, scene_name=scene_name)
        self._total_shapes = max(0, int(total_shapes))
        self._rng = random.Random(seed)
        self._shapes: list[ShapeSpriteState] = []
        self._create_shapes()
        self._rng.shuffle(self._shapes)

    def bind_runtime(self, host: object) -> None:
        """Initialize random shape positions using virtual screen bounds."""
        vr = virtual_resolution_for(host)
        screen_rect = getattr(host, "screen_rect")
        width, height = vr.physical_to_virtual_size(screen_rect.size)
        self._randomize_positions(width, height)
        # Sprites are source surfaces: rebuild them physical-sized so a scaled
        # display shows finer detail instead of upscaling the design bitmap.
        if not vr.is_identity:
            self._rebuild_sprites_physical(vr)

    def on_direct_update(self, host: object, dt_seconds: float) -> None:
        """Advance shape centers by velocity * dt and bounce off screen boundaries.

        Motion integrates in virtual pixels; the bounce bounds are the physical
        screen converted through the host's virtual resolution.
        """
        vr = virtual_resolution_for(host)
        screen_rect = getattr(host, "screen_rect")
        width, height = vr.physical_to_virtual_size(
            (int(screen_rect.width), int(screen_rect.height))
        )
        frame_delta = max(0.0, float(dt_seconds))
        for shape in self._shapes:
            shape.center_x += shape.velocity_x * frame_delta
            shape.center_y += shape.velocity_y * frame_delta

            if shape.center_x - shape.radius <= 0:
                shape.center_x = float(shape.radius)
                shape.velocity_x = abs(shape.velocity_x)
            elif shape.center_x + shape.radius >= width:
                shape.center_x = float(width - shape.radius)
                shape.velocity_x = -abs(shape.velocity_x)

            if shape.center_y - shape.radius <= 0:
                shape.center_y = float(shape.radius)
                shape.velocity_y = abs(shape.velocity_y)
            elif shape.center_y + shape.radius >= height:
                shape.center_y = float(height - shape.radius)
                shape.velocity_y = -abs(shape.velocity_y)

    def draw_direct(self, host: object, surface: pygame.Surface, _theme: object) -> None:
        """Blit current shape sprites through a VirtualCanvas (virtual coords)."""
        canvas = VirtualCanvas(surface, virtual_resolution_for(host))
        for shape in self._shapes:
            left = round(shape.center_x - shape.radius)
            top = round(shape.center_y - shape.radius)
            canvas.blit(shape.sprite, (left, top))

    def _create_shapes(self) -> None:
        """Divide total_shapes evenly among all available shape types."""
        num_types = len(MOVING_SHAPES_DEFINITIONS)
        if num_types == 0:
            return
        base, remainder = divmod(self._total_shapes, num_types)
        for i, (num_sides, is_star) in enumerate(MOVING_SHAPES_DEFINITIONS):
            count = base + (1 if i < remainder else 0)
            for _ in range(count):
                radius = self._rng.randint(*MOVING_SHAPES_RADIUS_RANGE)
                base_color = self._rng.choice(DEMO_SHAPE_COLOURS)
                fill_alpha = self._rng.randint(*MOVING_SHAPES_ALPHA_RANGE)
                border_alpha = self._rng.randint(*MOVING_SHAPES_ALPHA_RANGE)
                fill_color = (*base_color, fill_alpha)
                border_color = (*DEMO_BORDER_BASE_COLOUR, border_alpha)
                start_deg = self._rng.uniform(0.0, 360.0) if num_sides else 0.0
                sprite = self._render_sprite(
                    num_sides, is_star, start_deg, radius, fill_color, border_color,
                    radius_inset=3, border_width=3,
                )
                velocity_x, velocity_y = self._random_velocity()
                self._shapes.append(
                    ShapeSpriteState(
                        radius=int(radius),
                        sprite=sprite,
                        center_x=0.0,
                        center_y=0.0,
                        velocity_x=velocity_x,
                        velocity_y=velocity_y,
                        num_sides=num_sides,
                        is_star=is_star,
                        start_deg=start_deg,
                        fill_color=fill_color,
                        border_color=border_color,
                        border_inset=3,
                    )
                )

    def _rebuild_sprites_physical(self, vr: VirtualResolution) -> None:
        """Re-render every cached sprite at its physical (scaled) radius."""
        for shape in self._shapes:
            shape.sprite = self._render_sprite(
                shape.num_sides,
                shape.is_star,
                shape.start_deg,
                vr.resolve(shape.radius),
                shape.fill_color,
                shape.border_color,
                radius_inset=vr.resolve(shape.border_inset),
                border_width=vr.resolve(self._POLYGON_BORDER_WIDTH),
            )

    def _render_sprite(
        self,
        num_sides: int,
        is_star: bool,
        start_deg: float,
        radius: int,
        fill_color: tuple,
        border_color: tuple,
        *,
        radius_inset: int,
        border_width: int,
    ) -> pygame.Surface:
        """Render one sprite surface at the given (already physical) radius.

        All drawing happens in the sprite's own pixel space, so the caller
        decides whether *radius* is a design or a physical value.
        """
        diameter = radius * 2
        sprite = pygame.Surface((diameter, diameter), pygame.SRCALPHA)
        if num_sides == 0:
            center = (radius, radius)
            pygame.draw.circle(sprite, border_color, center, radius)
            pygame.draw.circle(sprite, fill_color, center, max(1, radius - radius_inset))
            return sprite
        center_x = float(radius)
        center_y = float(radius)
        outer_r = float(radius - 1)
        inner_r = outer_r * 0.5
        num_points = num_sides * 2 if is_star else num_sides
        step_deg = 360.0 / num_points
        points = []
        for i in range(num_points):
            angle_deg = start_deg + step_deg * i
            angle_rad = math.radians(angle_deg)
            point_r = (inner_r if i % 2 else outer_r) if is_star else outer_r
            px = center_x + math.cos(angle_rad) * point_r
            py = center_y + math.sin(angle_rad) * point_r
            points.append((round(px), round(py)))
        pygame.draw.polygon(sprite, fill_color, points)
        pygame.draw.polygon(sprite, border_color, points, width=border_width)
        return sprite

    def _random_velocity(self) -> tuple[float, float]:
        """Create a random velocity vector with bounded speed."""
        speed = MOVING_SHAPES_SPEED_BASE + self._rng.uniform(0.0, MOVING_SHAPES_SPEED_VARIANCE)
        angle = self._rng.uniform(0.0, math.tau)
        velocity_x = math.cos(angle) * speed
        velocity_y = math.sin(angle) * speed
        return velocity_x, velocity_y

    def _randomize_positions(self, width: int, height: int) -> None:
        """Initialize random on-screen starting positions using current bounds."""
        for shape in self._shapes:
            min_x = shape.radius
            max_x = max(min_x, int(width) - shape.radius)
            min_y = shape.radius
            max_y = max(min_y, int(height) - shape.radius)
            shape.center_x = float(self._rng.randint(min_x, max_x))
            shape.center_y = float(self._rng.randint(min_y, max_y))
