"""Harness for render-zoom probes.

Imported by ``test_*`` modules (this file is deliberately not named ``test_*``, so
``unittest discover`` does not collect it). It builds the *real* paths — a
``WindowControl`` drawn through its own zoom code, pointer events routed through
the window transform — so a probe measures what a user sees rather than a
re-implementation of it.

Rules encoded here, from the scaling-core contract:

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


# ---------------------------------------------------------------------------
# Theme / window
# ---------------------------------------------------------------------------

def ensure_display(width: int = 1920, height: int = 1080) -> None:
    """Make sure a pygame display exists.

    Chrome visuals and canvas controls rasterise onto real surfaces
    (``Surface(...).convert()``), which raises "video system not initialized" when
    another test module has quit the display earlier in the suite run. Probes
    therefore re-arm it instead of assuming import order.
    """
    if pygame.display.get_surface() is None:
        pygame.init()
        pygame.display.set_mode((int(width), int(height)))


def theme() -> ColorTheme:
    """A real theme with the font roles chrome and controls need.

    ``default`` is the fallback every unregistered role resolves to; without it a
    control asking for its own role (spinner, dropdown, ...) raises
    ``unknown font role``, which reads as a factory bug instead of a harness gap.
    """
    ensure_display()
    built = ColorTheme()
    built.register_font_role("default", size=16)
    built.register_font_role("body", size=16)
    built.register_font_role("title", size=14)
    built.graphics_factory = BuiltInGraphicsFactory(built, scale=1.0)
    return built


def scaled_theme(scale: float = 2.0) -> ColorTheme:
    """A theme whose graphics factory resolves design pixels at *scale* —
    what the application theme carries on a high-resolution display with a
    lower reference resolution (e.g. 4K output, 1080p authoring reference).

    Mirrors the production wiring (``gui_application``): the FontManager
    display_scale and the assigned factory are set together, so
    ``factory_for``/``scaled()`` compose the same effective scale the draw uses.
    """
    built = theme()
    built.display_scale = scale
    built.graphics_factory = BuiltInGraphicsFactory(built, scale=scale)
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
    """Attach *control* to a window, draw once at *zoom*, and return the window."""
    if window_rect is None:
        authored = Rect(control.rect)
        window_rect = Rect(0, 0, max(authored.right + 40, 400), max(authored.bottom + 40, 300))
    window = make_window(zoom, size=window_rect.size, topleft=window_rect.topleft)
    window.add_child(control)
    draw(window, theme())
    return window


# ---------------------------------------------------------------------------
# Drawing and assertions
# ---------------------------------------------------------------------------

def draw(window: WindowControl, theme_: ColorTheme) -> pygame.Surface:
    """Draw the window through its own draw entry point onto a *screen-sized* surface.

    The window blits its canvas at ``display_rect.topleft``, so a surface sized to
    the window alone clips everything below/right of that origin — a probe then
    reads black where the control is painted. Screen-space bands are therefore
    valid against the returned surface.
    """
    ensure_display()
    # Big enough to contain the window at its display position (zero-origin screen
    # space), without allocating a full screen for every probe.
    size = (max(1, int(window.display_rect.right)), max(1, int(window.display_rect.bottom)))
    surface = pygame.Surface(size, pygame.SRCALPHA)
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
    bounds = Rect(0, 0, surface.get_width(), surface.get_height())
    area = bounds if rect is None else Rect(rect).clip(bounds)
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
        self.screen_rect_for = None

    def is_owned_by(self, owner_id) -> bool:
        return self.owner_id is not None and str(owner_id) == self.owner_id

    def begin(
        self,
        owner_id,
        rect,
        motion_threshold=None,
        hysteresis=0,
        *,
        block_pointer=None,
        use_relative_motion=False,
        screen_rect_for=None,
        **kwargs,
    ) -> None:
        self.owner_id = str(owner_id)
        self.lock_rect = Rect(rect) if rect is not None else None
        self.use_relative_motion = bool(use_relative_motion)
        self.screen_rect_for = screen_rect_for

    def end(self, owner_id=None) -> None:
        self.owner_id = None
        self.lock_rect = None
        self.use_relative_motion = False
        self.screen_rect_for = None


class StubTimers:
    """Minimal timer service for controls that schedule repeat activations."""

    def __init__(self) -> None:
        self.timers: dict[str, tuple[float, object]] = {}

    def add_timer(self, timer_id, interval, callback, *args, **kwargs) -> None:
        self.timers[str(timer_id)] = (float(interval), callback)

    def remove_timer(self, timer_id, *args, **kwargs) -> bool:
        return self.timers.pop(str(timer_id), None) is not None

    def has_timer(self, timer_id) -> bool:
        return str(timer_id) in self.timers


class StubOverlay:
    """Minimal overlay manager: records what was shown, dismisses on request."""

    def __init__(self) -> None:
        self.shown: list[str] = []
        self.themes: dict[str, object] = {}

    def show(self, owner_id, control, **kwargs) -> None:
        self.shown.append(str(owner_id))
        self.themes[str(owner_id)] = kwargs.get("theme")

    def hide(self, owner_id) -> bool:
        return True

    def hide_all(self) -> int:
        return 0

    def has_overlay(self, owner_id) -> bool:
        return str(owner_id) in self.shown


class StubApp:
    """Minimal host for controls that drag: pointer capture, lock area, pointer."""

    def __init__(self) -> None:
        self.pointer_capture = StubPointerCapture()
        self.lock_area: Rect | None = None
        self.logical_pointer_pos = (0, 0)
        self.locking_object = None
        self.mouse_point_locked = False
        self.lock_point_pos = None
        self.pointer_positions: list[tuple[int, int]] = []
        self.synced_positions: list[tuple[int, int]] = []
        self.timers = StubTimers()
        self.theme = theme()
        # Some chrome controls clamp menus/flyouts against the host surface.
        ensure_display()
        self.surface = pygame.Surface((1280, 720), pygame.SRCALPHA)
        self.screen_rect = self.surface.get_rect()
        self.overlay = StubOverlay()

    # pointer services the controls call
    def set_logical_pointer_position(self, pos, *, apply_constraints: bool = True) -> None:
        self.logical_pointer_pos = (int(pos[0]), int(pos[1]))

    def pointer_position_for(self, control):
        return tuple(self.logical_pointer_pos)

    def set_pointer_from_control(self, control, pos) -> None:
        self.logical_pointer_pos = (int(pos[0]), int(pos[1]))

    def sync_pointer_to_logical_position(self, pos) -> None:
        self.logical_pointer_pos = (int(pos[0]), int(pos[1]))
        self.synced_positions.append(self.logical_pointer_pos)

    def screen_rect_for_control(self, control, rect):
        """Owner-space rect -> screen space, exactly as the application does it."""
        from gui_do.app.view_transform import transform_for

        if rect is None:
            return None
        if isinstance(rect, pygame.Rect):
            source = pygame.Rect(rect)
        else:
            source = pygame.Rect(int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))
        mapped = transform_for(control).window_to_screen_rect(source)
        return (mapped.left, mapped.top, mapped.width, mapped.height)


# ---------------------------------------------------------------------------
# Space conversion (screen <-> window)
# ---------------------------------------------------------------------------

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


def screen_from_window_point(window: WindowControl, point: tuple[int, int], zoom: float) -> tuple[int, int]:
    """Inverse of :func:`window_point_for`: a control-space point as screen space."""
    transform = ViewTransform(zoom=float(zoom), origin=(window.rect.x, window.rect.y))
    return transform.window_to_screen_point((int(point[0]), int(point[1])))


def event(
    kind: EventType,
    pos,
    *,
    button: int = 1,
    rel=None,
    wheel_y: float = 0.0,
    view_zoom: float = 1.0,
    view_origin=(0, 0),
) -> GuiEvent:
    """A pointer event at *pos* (window space).

    ``view_zoom``/``view_origin`` mirror the window's stamp: a render-zoomed window
    stamps every event it dispatches, and drag controls snapshot that transform at
    press to convert the captured pointer back into their own space.
    """
    return GuiEvent(
        kind=kind,
        type=0,
        pos=(int(pos[0]), int(pos[1])) if pos is not None else None,
        rel=(int(rel[0]), int(rel[1])) if rel is not None else None,
        raw_rel=(int(rel[0]), int(rel[1])) if rel is not None else None,
        button=button,
        wheel_y=wheel_y,
        view_zoom=float(view_zoom),
        view_origin=(int(view_origin[0]), int(view_origin[1])),
    )


def presses(control, window_point, app=None, theme_=None) -> bool:
    """Deliver a press to *control* (window space)."""
    return bool(control.handle_event(event(EventType.MOUSE_BUTTON_DOWN, window_point), app, theme_))


def releases(control, window_point, app=None, theme_=None) -> bool:
    """Deliver a release to *control* (window space)."""
    return bool(control.handle_event(event(EventType.MOUSE_BUTTON_UP, window_point), app, theme_))


def click(control, window_point, theme_=None, app_=None) -> bool:
    """Press *control* at *window_point*."""
    return presses(control, window_point, app_, theme_)


__all__ = [
    "DEEP_ZOOMS",
    "ZOOMS",
    "StubApp",
    "StubPointerCapture",
    "StubTimers",
    "assert_draw_twice_identical",
    "assert_rects_restored",
    "assert_zoomed",
    "click",
    "draw",
    "ensure_display",
    "event",
    "make_window",
    "painted_pixels",
    "presses",
    "releases",
    "screen_from_window_point",
    "screen_point_for",
    "snapshot_rects",
    "theme",
    "window_point_for",
]
