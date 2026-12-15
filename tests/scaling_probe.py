"""Harness for render-zoom probes.

Imported by ``test_*`` modules (this file is deliberately not named ``test_*``, so
``unittest discover`` does not collect it). It builds the *real* paths — a
``WindowControl`` drawn through its own zoom code, pointer events routed through
the window transform — so a probe measures what a user sees rather than a
re-implementation of it.

Rules encoded here, from ``plans/controls-demo-scaling/01-scaling-core-spec.md``:

- a probe that fits at zoom 1.0 proves nothing, so :func:`assert_zoomed` fails a
  probe that did not actually shrink;
- assert drawn geometry as a ratio of the natural geometry, never as absolute
  pixels from one run;
- draw twice and compare, because a geometry-mutating draw with a wrong restore
  is stable for one frame;
- drive gestures through the control's real event entry point with a stub app
  that implements the pointer-capture surface, never by setting ``dragging``.
"""

from __future__ import annotations

import pygame
from pygame import Rect

from gui_do.app.view_transform import ViewTransform
from gui_do.controls.chrome.window_control import WindowControl
from gui_do.events.gui_event import EventType, GuiEvent
from gui_do.graphics.built_in_factory import BuiltInGraphicsFactory
from gui_do.theme.color_theme import ColorTheme

ZOOMS = (1.0, 0.75, 0.5, 0.35)
DEEP_ZOOMS = (0.25, 0.35)


def ensure_display(width: int = 1920, height: int = 1080) -> None:
    """Make sure a pygame display exists.

    Chrome visuals and canvas controls rasterise onto real surfaces
    (`Surface(...).smoothscale/convert()`), which raises "video system not
    initialized" when another test module has quit the display earlier in the
    suite run. Probes therefore re-arm it instead of assuming import order.
    """
    if pygame.display.get_surface() is None:
        pygame.init()
        pygame.display.set_mode((int(width), int(height)))


# ---------------------------------------------------------------------------
# Theme / window
# ---------------------------------------------------------------------------

def theme() -> ColorTheme:
    """A real theme with the font roles chrome and labels need.

    A bare ``ColorTheme`` raises ``unknown font role: 'title'`` while building
    window chrome, which reads as a factory bug instead of a harness gap.
    """
    ensure_display()
    built = ColorTheme()
    built.register_font_role("body", size=16)
    built.register_font_role("title", size=14)
    built.graphics_factory = BuiltInGraphicsFactory(built, scale=1.0)
    return built


def make_window(
    zoom: float = 1.0,
    *,
    size: tuple[int, int] = (1536, 864),
    topleft: tuple[int, int] = (200, 120),
) -> WindowControl:
    """A window whose *content* is ``size``, positioned at *topleft*, at *zoom*."""
    ensure_display()
    window = WindowControl("probe_window", (int(size[0]), int(size[1])), "Probe")
    window.rect = Rect(int(topleft[0]), int(topleft[1]), int(size[0]), int(size[1]) + 24)
    window.zoom = float(zoom)
    return window


def windowed(control, zoom: float = 1.0, *, window_rect: Rect | None = None):
    """Attach *control* to a window, draw once at *zoom*, and return the window.

    The control keeps its authored (design) rect; the draw re-places and restores
    the subtree exactly as the application does.
    """
    if window_rect is None:
        authored = Rect(control.rect)
        window_rect = Rect(0, 0, max(authored.right + 40, 400), max(authored.bottom + 40, 300))
    window = make_window(zoom, size=window_rect.size, topleft=window_rect.topleft)
    window.add_child(control)
    draw(window, theme())
    return window


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------

def draw(window: WindowControl, theme_: ColorTheme) -> pygame.Surface:
    """Draw the window through its own draw entry point and return the surface."""
    surface = pygame.Surface(window.display_rect.size, pygame.SRCALPHA)
    window.draw(surface, theme_)
    return surface


def snapshot_rects(node) -> list[tuple[object, Rect]]:
    """Every rect in *node*'s subtree, in draw order."""
    entries: list[tuple[object, Rect]] = [(node, Rect(node.rect))]
    stack = list(getattr(node, "children", ()))
    while stack:
        child = stack.pop()
        rect = getattr(child, "rect", None)
        if isinstance(rect, Rect):
            entries.append((child, Rect(rect)))
        stack.extend(getattr(child, "children", ()))
    return entries


def assert_zoomed(testcase, zoom: float) -> None:
    """Fail when a probe claims to test scaling but did not shrink anything."""
    testcase.assertLess(float(zoom), 0.999, "probe did not reach a zoomed window")
    testcase.assertGreater(float(zoom), 0.0, "zoom must be positive")


def assert_rects_restored(testcase, snapshot) -> None:
    """Every rect in the subtree must be back to its pre-draw value."""
    for node, before in snapshot:
        testcase.assertEqual(
            tuple(before),
            tuple(node.rect),
            f"{getattr(node, 'control_id', node)!r} rect was not restored after the draw",
        )


def assert_draw_twice_identical(testcase, window, theme_: ColorTheme) -> None:
    """A draw path that mutates geometry and restores wrongly drifts on frame 2."""
    first = snapshot_rects(window)
    draw(window, theme_)
    after_first = snapshot_rects(window)
    draw(window, theme_)
    after_second = snapshot_rects(window)
    testcase.assertEqual(
        [(id(n), tuple(r)) for n, r in first], [(id(n), tuple(r)) for n, r in after_first]
    )
    testcase.assertEqual(
        [(id(n), tuple(r)) for n, r in after_first], [(id(n), tuple(r)) for n, r in after_second]
    )


def painted_pixels(surface: pygame.Surface, rect: Rect | None = None) -> int:
    """Count non-transparent pixels (optionally inside *rect*)."""
    area = Rect(0, 0, surface.get_width(), surface.get_height()) if rect is None else Rect(rect).clip(
        Rect(0, 0, surface.get_width(), surface.get_height())
    )
    count = 0
    for x in range(area.left, area.right):
        for y in range(area.top, area.bottom):
            if surface.get_at((x, y))[3]:
                count += 1
    return count


# ---------------------------------------------------------------------------
# Pointer input
# ---------------------------------------------------------------------------

class StubPointerCapture:
    """The pointer-capture surface a drag control talks to."""

    def __init__(self) -> None:
        self.owner_id: str | None = None
        self.lock_rect: Rect | None = None
        self.use_relative_motion = False
        self._screen_rect_for = None

    def is_owned_by(self, owner_id) -> bool:
        return self.owner_id is not None and str(owner_id) == self.owner_id

    def begin(self, owner_id, rect, motion_threshold=None, hysteresis=0, *, block_pointer=None, **kwargs) -> None:
        self.owner_id = str(owner_id)
        self.rect_at_press = Rect(rect)
        self._start = (int(rect.centerx), int(rect.centery)) if rect is not None else (0, 0)
        self._ex = False
        self.lock_rect = Rect(rect) if rect is not None else None

    def end(self, owner_id=None) -> None:
        self.owner_id = None
        self.lock_rect = None


class StubApp:
    """Minimal host for controls that drag: pointer capture, lock area, pointer."""

    def __init__(self, logical_pointer_pos=(0, 0)) -> None:
        self.pointer_capture = StubPointerCapture()
        self.lock_area: Rect | None = None
        self.logical_pointer_pos = tuple(logical_pointer_pos)
        self.locking_object = None
        self.mouse_point_locked = False
        self.lock_point_pos = None
        self.pointer_positions: list[tuple[int, int]] = []

    # pointer services the controls call
    def set_logical_pointer_position(self, pos, *, apply_constraints: bool = True) -> None:
        self.logical_pointer_pos = (int(pos[0]), int(pos[1]))

    def pointer_position_for(self, control):
        return tuple(self.logical_pointer_pos)

    def set_pointer_from_control(self, control, pos) -> None:
        self.logical_pointer_pos = (int(pos[0]), int(pos[1]))

    def sync_pointer_to_logical_position(self, pos) -> None:
        self.logical_pointer_pos = (int(pos[0]), int(pos[1]))


def screen_point_for(window: WindowControl, drawn_rect: Rect, zoom: float) -> tuple[int, int]:
    """Where a rect that was drawn in canvas space actually appears on screen."""
    if abs(float(zoom) - 1.0) < 1e-6:
        return (int(drawn_rect.centerx), int(drawn_rect.centery))
    display = window.display_rect
    return (int(display.left + drawn_rect.centerx), int(display.top + drawn_rect.centery))


def window_point_for(window: WindowControl, screen_point: tuple[int, int], zoom: float) -> tuple[int, int]:
    """The window-space point the window hands its children for *screen_point*."""
    transform = ViewTransform(zoom=float(zoom), origin=(window.rect.x, window.rect.y))
    return transform.screen_to_window_point((int(screen_point[0]), int(screen_point[1])))


def event(kind: EventType, pos, *, button: int = 1, rel=None, wheel_y: float = 0.0) -> GuiEvent:
    """A pointer event at *pos* (window space) with no window stamp."""
    return GuiEvent(
        kind=kind,
        type=0,
        pos=(int(pos[0]), int(pos[1])) if pos is not None else None,
        rel=(int(rel[0]), int(rel[1])) if rel is not None else None,
        raw_rel=(int(rel[0]), int(rel[1])) if rel is not None else None,
        button=button,
        wheel_y=wheel_y,
    )


def click(control, window_point, theme_=None, app_=None) -> bool:
    return bool(control.handle_event(event(EventType.MOUSE_BUTTON_DOWN, window_point), app_, theme_))
