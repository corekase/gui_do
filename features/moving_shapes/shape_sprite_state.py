"""Per-shape runtime state for the bouncing shapes demo feature."""

from __future__ import annotations

from dataclasses import dataclass, field

import pygame


@dataclass
class ShapeSpriteState:
    """Per-shape cached sprite with runtime position and velocity.

    Positions, radii and velocities live in *virtual* (design) pixels; the
    cached ``sprite`` surface is physical-sized (rebuilt at bind time when the
    display scale differs from 1.0) so it presents crisply at any resolution.
    The geometry/color fields let the feature rebuild the sprite at a physical
    radius without re-rolling randomness.
    """

    radius: int
    sprite: pygame.Surface
    center_x: float
    center_y: float
    velocity_x: float
    velocity_y: float
    #: 0 means circle; otherwise a polygon with *num_sides* points.
    num_sides: int = 0
    is_star: bool = False
    start_deg: float = 0.0
    fill_color: tuple = field(default_factory=tuple)
    border_color: tuple = field(default_factory=tuple)
    #: Design-px inset between the border circle and the fill circle.
    border_inset: int = 3


__all__ = ["ShapeSpriteState"]
