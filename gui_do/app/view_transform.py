"""The single place that converts between screen space and window space.

A render-zoomed window keeps its natural (design) geometry and draws it scaled.
Two coordinate spaces therefore exist:

* **screen space** — what the OS, the pointer capture cage and the drawn cursor
  use;
* **window space** — the natural coordinates a window's subtree hit-tests and
  lays out in.

Every conversion goes through :class:`ViewTransform`. Nothing else may apply a
zoom by hand; doing so is how the same conversion ended up duplicated across the
pointer, capture, hit-testing and drawing paths.
"""

from __future__ import annotations

from dataclasses import dataclass

from pygame import Rect

Point = tuple[int, int]
RectTuple = tuple[int, int, int, int]


@dataclass(frozen=True)
class ViewTransform:
    """Uniform scale + origin of one render-zoomed window."""

    zoom: float = 1.0
    origin: Point = (0, 0)

    @property
    def is_identity(self) -> bool:
        return abs(self.zoom - 1.0) < 1e-6

    def window_to_screen_point(self, point: Point) -> Point:
        if self.is_identity:
            return (int(point[0]), int(point[1]))
        ox, oy = self.origin
        return (
            int(round(ox + (point[0] - ox) * self.zoom)),
            int(round(oy + (point[1] - oy) * self.zoom)),
        )

    def screen_to_window_point(self, point: Point) -> Point:
        if self.is_identity:
            return (int(point[0]), int(point[1]))
        ox, oy = self.origin
        return (
            int(round(ox + (point[0] - ox) / self.zoom)),
            int(round(oy + (point[1] - oy) / self.zoom)),
        )

    def screen_to_window_delta(self, delta: Point) -> Point:
        if self.is_identity:
            return (int(delta[0]), int(delta[1]))
        return (int(round(delta[0] / self.zoom)), int(round(delta[1] / self.zoom)))

    def window_to_screen_rect(self, rect: Rect) -> Rect:
        if self.is_identity:
            return Rect(rect)
        x, y = self.window_to_screen_point((rect.x, rect.y))
        return Rect(x, y, max(1, int(round(rect.width * self.zoom))), max(1, int(round(rect.height * self.zoom))))


IDENTITY = ViewTransform()


def zoom_of(node: object) -> float:
    """Render zoom declared by a node (windows carry it; containers do not)."""
    return float(getattr(node, "zoom", 1.0) or 1.0)


def transform_for(control: object, *, depth: int = 8) -> ViewTransform:
    """View transform of the window containing ``control``.

    Walks the ancestor chain to the first node carrying a non-unit ``zoom`` and
    uses that node's rect origin, so a control never needs to know how deep it
    sits inside the window.
    """
    node = control
    for _ in range(depth):
        node = getattr(node, "parent", None)
        if node is None:
            return IDENTITY
        zoom = zoom_of(node)
        if abs(zoom - 1.0) < 1e-6:
            continue
        rect = getattr(node, "rect", None)
        if rect is None:
            return IDENTITY
        return ViewTransform(zoom=zoom, origin=(int(rect.x), int(rect.y)))
    return IDENTITY
