"""Drawing primitives in virtual coordinates — the common facade for gui_do drawing.

Every pygame drawing command has a :class:`VirtualCanvas` equivalent that takes
**virtual-resolution** position/size arguments (the coordinates features are
authored in) and produces the scaled physical values on the underlying surface.
Metric arguments (line widths, radii) resolve through
:meth:`gui_do.app.virtual_resolution.VirtualResolution.resolve` so thicknesses
stay proportional at any display resolution.

Method names mirror pygame's so consumer code stays simple and familiar::

    canvas.blit(icon, (x, y))          # virtual position
    canvas.rect(color, rect, width=2)  # virtual rect, resolved width
    canvas.circle(color, center, r)    # virtual center/radius

Contract:

* destinations and geometry are **virtual**;
* source surfaces (fonts, factory bitmaps) are expected **already physical** —
  the graphics factory and font facade render at display scale for crispness;
* ``blit``'s ``area`` argument indexes the *source* surface and passes through
  in source pixels;
* when the resolution is the identity (scale 1.0, no offset) every call
  delegates straight to the raw pygame surface/primitive at zero overhead.

Nothing else may apply a scale factor by hand when drawing; this canvas and
:class:`gui_do.app.virtual_resolution.VirtualResolution` are the only
authorities.
"""

from __future__ import annotations

from typing import Any

import pygame

from ..app.virtual_resolution import Point, Size, VirtualResolution

Color = Any  # pygame colour tuple(s); kept loose to match pygame's own typing
Points = Any  # sequence of virtual points

_flood_fill_order: str | None = None


def _flood_fill_arg_order() -> str:
    """Detect the native ``flood_fill`` argument order (probed once).

    pygame takes ``(surface, color, start_pos)`` while pygame-ce takes
    ``(dest, pos, color, ...)``. A probe call with the pygame-ce order raises
    ``ValueError`` on plain pygame (the point tuple is read as a colour), which
    distinguishes the two builds without version sniffing.
    """
    global _flood_fill_order
    if _flood_fill_order is None:
        probe = pygame.Surface((4, 4))
        probe.fill((0, 0, 0))
        try:
            pygame.draw.flood_fill(probe, (0, 0), (255, 0, 0))
            _flood_fill_order = "ce"
        except ValueError:
            _flood_fill_order = "plain"
    return _flood_fill_order


class VirtualCanvas:
    """A pygame surface addressed in virtual-resolution coordinates."""

    __slots__ = ("_identity", "_resolution", "_surface")

    def __init__(self, surface: pygame.Surface, resolution: VirtualResolution) -> None:
        self._surface = surface
        self._resolution = resolution
        self._identity = resolution.is_identity

    # -- introspection -----------------------------------------------------

    @property
    def surface(self) -> pygame.Surface:
        """The underlying physical surface."""
        return self._surface

    @property
    def resolution(self) -> VirtualResolution:
        """The virtual->physical profile this canvas draws through."""
        return self._resolution

    @property
    def is_identity(self) -> bool:
        return self._identity

    @property
    def scale_factor(self) -> float:
        return self._resolution.scale_factor

    @property
    def virtual_size(self) -> Size:
        """The surface size expressed in virtual units."""
        return self._resolution.physical_to_virtual_size(self._surface.get_size())

    def get_size(self) -> Size:
        """The physical surface size (the surface itself is physical)."""
        return self._surface.get_size()

    def get_rect(self) -> pygame.Rect:
        """The physical surface rect."""
        return self._surface.get_rect()

    def resolve(self, pixels: float) -> int:
        """Resolve one axis-independent metric to physical pixels."""
        return self._resolution.resolve(pixels)

    def to_physical_point(self, point: Point) -> Point:
        """Project one virtual point to physical pixels."""
        return self._resolution.virtual_to_physical_point(point)

    def to_physical_rect(self, rect: pygame.Rect) -> pygame.Rect:
        """Project one virtual rect to physical pixels."""
        return self._resolution.virtual_to_physical_rect(rect)

    # -- surface operations --------------------------------------------------

    def blit(self, source: pygame.Surface, dest: Point, area: pygame.Rect | None = None,
             special_flags: int = 0) -> None:
        """Blit *source* (already physical) at a virtual destination."""
        if self._identity:
            self._surface.blit(source, dest, area, special_flags)
            return
        position = dest.topleft if isinstance(dest, pygame.Rect) else dest
        self._surface.blit(source, self._resolution.virtual_to_physical_point(position), area, special_flags)

    def fill(self, color: Color, rect: pygame.Rect | None = None) -> None:
        """Fill a virtual rect (or the whole physical surface when *rect* is None)."""
        if rect is None:
            self._surface.fill(color)
            return
        if self._identity:
            self._surface.fill(color, rect)
            return
        self._surface.fill(color, self._resolution.virtual_to_physical_rect(rect))

    def set_clip(self, rect: pygame.Rect | None) -> None:
        """Set the clip rect in virtual coordinates (None clears it)."""
        if rect is None:
            self._surface.set_clip(None)
            return
        if self._identity:
            self._surface.set_clip(rect)
            return
        self._surface.set_clip(self._resolution.virtual_to_physical_rect(rect))

    def get_clip(self) -> pygame.Rect | None:
        """The current clip rect in virtual coordinates (None when unclipped)."""
        clip = self._surface.get_clip()
        if clip is None:
            return None
        if self._identity:
            return pygame.Rect(clip)
        return self._resolution.physical_to_virtual_rect(clip)

    # -- pygame.draw equivalents (virtual coordinates) -----------------------

    def rect(self, color: Color, rect: pygame.Rect, width: int = 0) -> pygame.Rect:
        """Draw a rectangle outline (width 0 fills) in virtual coordinates."""
        if self._identity:
            return pygame.draw.rect(self._surface, color, rect, width)
        physical = self._resolution.virtual_to_physical_rect(rect)
        return pygame.draw.rect(self._surface, color, physical, self._resolve_width(width))

    def rectf(self, color: Color, rect: pygame.Rect) -> pygame.Rect:
        """Filled rectangle in virtual coordinates."""
        native = getattr(pygame.draw, "rectf", None)
        if native is not None:
            if self._identity:
                return native(self._surface, color, rect)
            return native(self._surface, color, self._resolution.virtual_to_physical_rect(rect))
        return self.rect(color, rect, width=0)

    def line(self, color: Color, start_pos: Point, end_pos: Point, width: int = 1) -> pygame.Rect:
        """Draw a line between virtual points."""
        if self._identity:
            return pygame.draw.line(self._surface, color, start_pos, end_pos, width)
        return pygame.draw.line(
            self._surface,
            color,
            self._resolution.virtual_to_physical_point(start_pos),
            self._resolution.virtual_to_physical_point(end_pos),
            self._resolve_width(width),
        )

    def lines(self, color: Color, closed: bool, points: Points, width: int = 1) -> pygame.Rect:
        """Draw a point list (optionally closed) in virtual coordinates."""
        if self._identity:
            return pygame.draw.lines(self._surface, color, closed, points, width)
        physical_points = [self._resolution.virtual_to_physical_point(p) for p in points]
        return pygame.draw.lines(self._surface, color, closed, physical_points, self._resolve_width(width))

    def circle(self, color: Color, center: Point, radius: float, width: int = 0) -> pygame.Rect:
        """Draw a circle outline (width 0 fills) at a virtual center/radius."""
        if self._identity:
            return pygame.draw.circle(self._surface, color, center, radius, width)
        return pygame.draw.circle(
            self._surface,
            color,
            self._resolution.virtual_to_physical_point(center),
            self._resolve_radius(radius),
            self._resolve_width(width),
        )

    def circlef(self, color: Color, center: Point, radius: float) -> pygame.Rect:
        """Filled circle in virtual coordinates."""
        native = getattr(pygame.draw, "circlef", None)
        if native is not None:
            if self._identity:
                return native(self._surface, color, center, radius)
            return native(
                self._surface,
                color,
                self._resolution.virtual_to_physical_point(center),
                self._resolve_radius(radius),
            )
        return self.circle(color, center, radius, width=0)

    def ellipse(self, color: Color, rect: pygame.Rect, width: int = 0) -> pygame.Rect:
        """Draw an ellipse inscribed in a virtual rect."""
        if self._identity:
            return pygame.draw.ellipse(self._surface, color, rect, width)
        return pygame.draw.ellipse(
            self._surface, color, self._resolution.virtual_to_physical_rect(rect), self._resolve_width(width)
        )

    def ellipsef(self, color: Color, rect: pygame.Rect) -> pygame.Rect:
        """Filled ellipse in virtual coordinates."""
        native = getattr(pygame.draw, "ellipsef", None)
        if native is not None:
            if self._identity:
                return native(self._surface, color, rect)
            return native(self._surface, color, self._resolution.virtual_to_physical_rect(rect))
        return self.ellipse(color, rect, width=0)

    def arc(self, color: Color, rect: pygame.Rect, start_angle: float, stop_angle: float,
            width: int = 1) -> pygame.Rect:
        """Draw an arc segment of a virtual rect."""
        if self._identity:
            return pygame.draw.arc(self._surface, color, rect, start_angle, stop_angle, width)
        return pygame.draw.arc(
            self._surface,
            color,
            self._resolution.virtual_to_physical_rect(rect),
            start_angle,
            stop_angle,
            self._resolve_width(width),
        )

    def polygon(self, color: Color, points: Points, width: int = 0) -> pygame.Rect:
        """Draw a polygon outline (width 0 fills) in virtual coordinates."""
        if self._identity:
            return pygame.draw.polygon(self._surface, color, points, width)
        physical_points = [self._resolution.virtual_to_physical_point(p) for p in points]
        return pygame.draw.polygon(self._surface, color, physical_points, self._resolve_width(width))

    def polygonf(self, color: Color, points: Points) -> pygame.Rect:
        """Filled polygon in virtual coordinates."""
        native = getattr(pygame.draw, "polygonf", None)
        if native is not None:
            if self._identity:
                return native(self._surface, color, points)
            physical_points = [self._resolution.virtual_to_physical_point(p) for p in points]
            return native(self._surface, color, physical_points)
        return self.polygon(color, points, width=0)

    def aaline(self, color: Color, start_pos: Point, end_pos: Point, width: int = 1) -> pygame.Rect:
        """Anti-aliased line between virtual points."""
        if self._identity:
            return pygame.draw.aaline(self._surface, color, start_pos, end_pos, width)
        return pygame.draw.aaline(
            self._surface,
            color,
            self._resolution.virtual_to_physical_point(start_pos),
            self._resolution.virtual_to_physical_point(end_pos),
            self._resolve_width(width),
        )

    def aalines(self, color: Color, closed: bool, points: Points) -> pygame.Rect:
        """Anti-aliased point list (optionally closed) in virtual coordinates."""
        if self._identity:
            return pygame.draw.aalines(self._surface, color, closed, points)
        physical_points = [self._resolution.virtual_to_physical_point(p) for p in points]
        return pygame.draw.aalines(self._surface, color, closed, physical_points)

    def aacircle(self, color: Color, center: Point, radius: float, width: int = 1) -> pygame.Rect:
        """Anti-aliased circle outline at a virtual center/radius."""
        native = getattr(pygame.draw, "aacircle", None)
        if native is None:
            raise AttributeError("pygame.draw.aacircle is not available in this pygame build")
        if self._identity:
            return native(self._surface, color, center, radius, width)
        return native(
            self._surface,
            color,
            self._resolution.virtual_to_physical_point(center),
            self._resolve_radius(radius),
            self._resolve_width(width),
        )

    def flood_fill(self, color: Color, pos: Point) -> None:
        """Flood-fill the same-colour area around a virtual start point.

        Mirrors :func:`pygame.draw.flood_fill` with a virtual *pos*; both native
        signatures are supported (pygame: ``surface, color, start_pos``;
        pygame-ce: ``dest, pos, color, fill_color=None, mixed_color=None``).
        """
        native = getattr(pygame.draw, "flood_fill", None)
        if native is None:
            raise AttributeError("pygame.draw.flood_fill is not available in this pygame build")
        start = pos if self._identity else self._resolution.virtual_to_physical_point(pos)
        if _flood_fill_arg_order() == "ce":
            return native(self._surface, start, color)
        return native(self._surface, color, start)

    # -- metric helpers -------------------------------------------------------

    def _resolve_width(self, width: int) -> int:
        if width <= 0:
            return width
        return self._resolution.resolve(width)

    def _resolve_radius(self, radius: float) -> int:
        return self._resolution.resolve(radius)
