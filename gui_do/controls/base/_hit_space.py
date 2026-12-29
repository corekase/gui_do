"""Hit-testing space for controls that lay out interactive sub-rects.

A render-zoomed window re-places its whole subtree for the duration of a draw and
restores it afterwards. Rects produced *during* that draw therefore describe the
window's canvas space, while event dispatch hands children points in window space.
A control with sub-rects (tab cells, toolbar buttons, crumbs, chip close buttons)
has to hit the geometry it painted, converted back through the window transform —
never a layout it derived independently, which drifts from the paint wherever text
metrics are non-linear (fonts do not scale exactly linearly, and their minimum
sizes are floors).

Both helpers keep that conversion in one place: the window transform is the single
authority for space, and the ratio comparison only decides whether the cached
layout is still the one on screen.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import Rect

from ...app.view_transform import transform_for

if TYPE_CHECKING:
    from .ui_node import UiNode


def draw_ratio(theme: object) -> float:
    """The ratio a theme resolves draw geometry at (1.0 for an unscaled theme)."""
    text_scale = getattr(theme, "text_scale", None)
    if isinstance(text_scale, (int, float)):
        return float(text_scale)
    factory = getattr(theme, "graphics_factory", None)
    scale = getattr(factory, "scale", 1.0)
    return float(scale) if isinstance(scale, (int, float)) else 1.0


def to_drawn_space(control: object, pos: tuple, drawn_zoom: float) -> tuple[int, int] | None:
    """Map a window-space point into the canvas space the last draw used.

    Returns ``None`` when the zoom changed since that draw (a tween moved the
    window, or nothing has been drawn yet): the caller then lays out in window
    space instead, because the cached canvas geometry is no longer on screen.
    """
    if not (isinstance(pos, tuple) and len(pos) == 2):
        return None
    transform = transform_for(control)
    if abs(float(transform.zoom) - float(drawn_zoom)) > 1e-6:
        return None
    point = (int(pos[0]), int(pos[1]))
    if transform.is_identity:
        return point
    screen_x, screen_y = transform.window_to_screen_point(point)
    return (screen_x - transform.origin[0], screen_y - transform.origin[1])


def hit_painted_rect(control: object, pos: tuple[int, int], drawn_rect: Rect | None, drawn_zoom: float, fallback_rect: Rect | None) -> bool:
    """True when *pos* lands on the rect that was painted.

    ``drawn_rect`` is the geometry recorded during the last draw (canvas space);
    ``fallback_rect`` is the control-space rect for when the zoom changed since that
    draw. Controls whose bars/thumbs are built from design constants use this so a
    press lands where the user sees the element.
    """
    point = to_drawn_space(control, pos, drawn_zoom)
    if point is not None and drawn_rect is not None:
        return bool(Rect(drawn_rect).collidepoint(point))
    return bool(fallback_rect is not None and fallback_rect.collidepoint(pos))


def display_scale(control: object) -> float:
    """Render zoom of the window containing *control* (1.0 outside a zoomed window)."""
    return float(transform_for(control).zoom)


def display_rect(control: UiNode, rect: Rect | None = None) -> Rect:
    """The on-screen rect for *control*'s geometry (or for *rect* in its space).

    A scene-level popup, a pointer-capture cage and an overlay all live in screen
    space; feeding them a design-space rect anchors them where the control is
    *not* drawn once its window is render-zoomed.
    """
    source = Rect(control.rect) if rect is None else Rect(rect)
    mapped = transform_for(control).window_to_screen_rect(source)
    return Rect(mapped.left, mapped.top, mapped.width, mapped.height)


__all__ = ["display_rect", "display_scale", "draw_ratio", "hit_painted_rect", "to_drawn_space"]
