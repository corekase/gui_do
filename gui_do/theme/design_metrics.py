"""Resolve design (natural) pixel metrics for the theme currently in effect.

A control draws with whatever theme was handed to ``draw``. Inside a
render-zoomed window that theme is a scaled view of the application theme, whose
graphics factory carries the draw ratio, so a control never needs to know its
own zoom: it routes its design-pixel constants through
:func:`resolve_design_size` and the factory applies the ratio exactly once.

The authorities stay where they are — ``gui_do.app.view_transform`` converts
coordinates between window and screen space, and the graphics factory stores and
applies the ratio. This module is only the accessor controls share, so that no
control repeats ``round(pixels * scale)`` (or forgets to).
"""

from __future__ import annotations


def resolve_design_size(theme: object, pixels: int, *, minimum: int = 1) -> int:
    """Scale a design-pixel metric for the theme in effect.

    ``theme`` is whatever ``draw`` received: the scaled view during a zoomed
    draw, the application theme otherwise. When it exposes a graphics factory
    with ``resolve_size`` the ratio is applied; otherwise the design value is
    returned unchanged, which keeps plain test themes and unscaled hosts
    working.

    ``minimum`` is the floor applied *after* scaling, so a caller that needs a
    value to survive deep zoom passes its own floor rather than relying on the
    design-size value.
    """
    size = int(pixels)
    factory = getattr(theme, "graphics_factory", None)
    resolve = getattr(factory, "resolve_size", None)
    if callable(resolve):
        resolved = int(resolve(size))
        if resolved > 0:
            size = resolved
    return max(int(minimum), size)


def measure_text_width(font: object | None, text: str, size: int) -> int:
    """Pixel width of *text* for *font*, with one design-size estimate fallback.

    Controls derive item geometry from text widths in two different rect spaces
    (draw, and event dispatch). A single helper keeps that fallback in one place
    instead of a blind ``except`` at each call site.
    """
    text_size = getattr(font, "text_size", None)
    if callable(text_size):
        measured = text_size(str(text))
        width = measured[0] if isinstance(measured, tuple) else measured
        return max(0, int(width))
    return max(1, len(str(text))) * max(1, int(size) // 2)


__all__ = ["measure_text_width", "resolve_design_size"]
