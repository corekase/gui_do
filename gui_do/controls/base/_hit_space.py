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

from ...app.view_transform import transform_for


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


__all__ = ["draw_ratio", "to_drawn_space"]
