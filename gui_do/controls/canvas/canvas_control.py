from collections import deque
from dataclasses import dataclass
from collections.abc import Callable
from typing import TYPE_CHECKING

from pygame import Rect, Surface

from ...events.gui_event import EventType, GuiEvent
from ..base.ui_node import UiNode

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme
    from ...graphics.built_in_factory import InteractiveVisuals


@dataclass
class CanvasEventPacket:
    kind: EventType
    pos: tuple | None = None
    local_pos: tuple | None = None
    rel: tuple | None = None
    button: int | None = None
    wheel_delta: float | None = None

    def is_mouse_motion(self) -> bool:
        return self.kind is EventType.MOUSE_MOTION

    def is_mouse_wheel(self) -> bool:
        return self.kind is EventType.MOUSE_WHEEL

    def is_mouse_down(self, button: int | None = None) -> bool:
        if self.kind is not EventType.MOUSE_BUTTON_DOWN:
            return False
        return button is None or self.button == int(button)

    def is_mouse_up(self, button: int | None = None) -> bool:
        if self.kind is not EventType.MOUSE_BUTTON_UP:
            return False
        return button is None or self.button == int(button)

    def is_left_down(self) -> bool:
        """Return True for a left-button press (button 1)."""
        return self.kind is EventType.MOUSE_BUTTON_DOWN and self.button == 1

    def is_left_up(self) -> bool:
        """Return True for a left-button release (button 1)."""
        return self.kind is EventType.MOUSE_BUTTON_UP and self.button == 1

    def is_right_down(self) -> bool:
        """Return True for a right-button press (button 3)."""
        return self.kind is EventType.MOUSE_BUTTON_DOWN and self.button == 3

    def is_right_up(self) -> bool:
        """Return True for a right-button release (button 3)."""
        return self.kind is EventType.MOUSE_BUTTON_UP and self.button == 3

    def is_middle_down(self) -> bool:
        """Return True for a middle-button press (button 2)."""
        return self.kind is EventType.MOUSE_BUTTON_DOWN and self.button == 2

    def is_middle_up(self) -> bool:
        """Return True for a middle-button release (button 2)."""
        return self.kind is EventType.MOUSE_BUTTON_UP and self.button == 2


class CanvasControl(UiNode):
    """Drawable canvas with an internal event queue.

    Resolution independence: the canvas draws in a *logical*
    (virtual-resolution) pixel space rather than physical pixels.
    ``logical_size`` is derived from the physical ``rect`` by the app-level
    display scale (stamped on mount via :meth:`UiNode.set_display_scale`), so a
    feature that authors its geometry against the virtual reference receives the
    same drawing dimensions at any display resolution; the finished virtual
    buffer is presented scaled to fill the physical rect. At display scale 1.0
    the logical size equals the rect and the unscaled draw path is
    byte-identical.

    Mouse events carry ``local_pos`` in the logical (virtual) space; use
    :meth:`local_to_logical` / :meth:`delta_to_logical` to convert physical-space
    points and deltas. :meth:`set_logical_size` pins an explicit logical size and
    opts out of the display-scale derivation.
    """

    def __init__(self, control_id: str, rect: Rect, max_events: int = 256) -> None:
        super().__init__(control_id, rect)
        # Logical size: the pixel space the canvas draws in, expressed in
        # *virtual-resolution* units. It is derived from the physical rect by
        # the app-level display scale (stamped on mount), so a feature that
        # authors against the virtual reference receives the same drawing
        # dimensions at any display resolution; presentation scales the
        # finished buffer up to the physical rect. ``set_logical_size`` pins an
        # explicit size and opts out of the derivation.
        self.logical_size: tuple[int, int] = (int(rect.width), int(rect.height))
        self._logical_explicit = False
        # Lazy backing: a zoomed window re-fits its canvases constantly, so a
        # rect-sized surface built here is usually wasted. Allocated on first use.
        self._canvas_backing: Surface | None = None
        self._canvas_capacity = (0, 0)
        self._canvas_size = (0, 0)
        self._canvas_view: Surface | None = None
        # Bumped whenever the canvas buffer is handed out for drawing: the
        # scaled presentation cache must not outlive a frame of new pixels.
        self._canvas_revision = 0
        self._events: deque[CanvasEventPacket] = deque(maxlen=max(1, int(max_events)))
        self.coalesce_motion_events = True
        self.overflow_mode = "drop_oldest"
        self.on_overflow: Callable[[int, int], None] | None = None
        self._dropped_events = 0
        self._visuals: InteractiveVisuals | None = None
        self._visual_size: tuple[int, int] | None = None

    def on_mount(self, _parent: "UiNode | None") -> None:
        # The display scale is stamped before mount; derive the virtual logical
        # size now so the first draw/hit already works in virtual units.
        self._sync_logical_size()

    def _sync_logical_size(self) -> None:
        """Derive the virtual logical size from the physical rect and display scale.

        Skipped once :meth:`set_logical_size` has pinned an explicit size. At
        display scale 1.0 the logical size equals the rect, preserving the
        unscaled (byte-identical) behaviour.
        """
        if self._logical_explicit:
            return
        scale = float(self._display_scale)
        if scale <= 0.0:
            scale = 1.0
        width = max(1, round(self.rect.width / scale))
        height = max(1, round(self.rect.height / scale))
        if (width, height) != self.logical_size:
            self.logical_size = (width, height)

    @property
    def canvas(self) -> Surface:
        self._ensure_canvas_size()
        assert self._canvas_view is not None
        # Conservative invalidation: callers obtain this surface to draw into it,
        # so the cached scaled copy is stale as soon as it is handed out.
        self._canvas_revision += 1
        return self._canvas_view

    def get_canvas_surface(self) -> Surface:
        return self.canvas

    def set_event_queue_limit(self, max_events: int) -> None:
        max_events = max(1, int(max_events))
        snapshot = list(self._events)[-max_events:]
        self._events = deque(snapshot, maxlen=max_events)

    def set_motion_coalescing(self, enabled: bool) -> None:
        self.coalesce_motion_events = bool(enabled)

    def set_overflow_handler(self, callback: Callable[[int, int], None] | None) -> None:
        self.on_overflow = callback

    def set_overflow_mode(self, mode: str) -> None:
        if mode not in ("drop_oldest", "drop_newest"):
            raise ValueError("mode must be drop_oldest or drop_newest")
        self.overflow_mode = mode

    def read_event(self) -> CanvasEventPacket | None:
        if not self._events:
            return None
        return self._events.popleft()

    def set_logical_size(self, width: int, height: int) -> None:
        """Change the canvas' design size (the pixel space it draws in).

        Pins an explicit logical size and opts out of the display-scale
        derivation, so the rect no longer determines it.
        """
        self._logical_explicit = True
        # Do not reset ``_canvas_size``: the resize path uses it as the old size
        # to preserve existing pixels and only clear newly exposed area.
        self.logical_size = (max(1, int(width)), max(1, int(height)))

    def _ensure_canvas_size(self) -> None:
        target_size = self.logical_size
        if self._canvas_backing is not None and self._canvas_size == target_size:
            return
        if self._canvas_backing is None:
            self._canvas_backing = Surface(target_size).convert_alpha()
            self._canvas_backing.fill((0, 0, 0, 0))
            self._canvas_capacity = target_size
            self._canvas_view = self._canvas_backing.subsurface(Rect((0, 0), target_size))
            self._canvas_size = target_size
            return
        old_width, old_height = self._canvas_size
        target_width, target_height = target_size
        capacity_width, capacity_height = self._canvas_capacity

        if target_width > capacity_width or target_height > capacity_height:
            resized = Surface(target_size).convert_alpha()
            resized.fill((0, 0, 0, 0))
            resized.blit(self._canvas_view or resized, (0, 0))
            self._canvas_backing = resized
            self._canvas_capacity = target_size
        else:
            if target_width > old_width:
                self._canvas_backing.fill((0, 0, 0, 0), Rect(old_width, 0, target_width - old_width, old_height))
            if target_height > old_height:
                self._canvas_backing.fill((0, 0, 0, 0), Rect(0, old_height, target_width, target_height - old_height))

        self._canvas_view = self._canvas_backing.subsurface(Rect((0, 0), target_size))
        self._canvas_size = target_size

    def handle_event(self, event: GuiEvent, _app: "GuiApplication", theme: "ColorTheme | None" = None) -> bool:
        if not self.visible or not self.enabled:
            return False

        self._ensure_canvas_size()

        raw = event.pos
        if not (isinstance(raw, tuple) and len(raw) == 2 and self.rect.collidepoint(raw)):
            return False

        # ``pos`` stays in the event's (physical) coordinate space; ``local_pos``
        # is mapped into the canvas' logical (virtual) drawing space so feature
        # hit-math matches the dimensions the feature draws in.
        local_physical = (int(raw[0]) - int(self.rect.left), int(raw[1]) - int(self.rect.top))
        local = self._map_local_to_logical(local_physical)

        if event.is_mouse_motion() and self.coalesce_motion_events and self._events:
            last = self._events[-1]
            if last.is_mouse_motion():
                self._events[-1] = CanvasEventPacket(
                    kind=event.kind,
                    pos=raw,
                    local_pos=local,
                    rel=event.rel,
                    button=event.button,
                    wheel_delta=event.wheel_delta,
                )
                self._dropped_events = 0
                return True

        packet = CanvasEventPacket(
            kind=event.kind,
            pos=raw,
            local_pos=local,
            rel=event.rel,
            button=event.button,
            wheel_delta=event.wheel_delta,
        )

        maxlen = self._events.maxlen
        if maxlen is not None and len(self._events) >= maxlen:
            self._dropped_events += 1
            if self.overflow_mode == "drop_newest":
                if self.on_overflow is not None:
                    self.on_overflow(self._dropped_events, len(self._events))
                return True
            if self.on_overflow is not None:
                self.on_overflow(self._dropped_events, len(self._events))

        self._events.append(packet)
        self._dropped_events = 0
        return event.is_mouse_down() or event.is_mouse_up() or event.is_mouse_motion() or event.is_mouse_wheel()

    def _map_local_to_logical(self, local: tuple[float, float]) -> tuple[float, float]:
        logical_w, logical_h = self.logical_size
        rect_w, rect_h = self.rect.width, self.rect.height
        if rect_w <= 0 or rect_h <= 0:
            return (float(local[0]), float(local[1]))
        return (
            float(local[0]) * logical_w / rect_w,
            float(local[1]) * logical_h / rect_h,
        )

    def local_to_logical(self, local: tuple[float, float]) -> tuple[float, float]:
        """Map a rect-space (physical) local point into logical (virtual) space."""
        return self._map_local_to_logical(local)

    def delta_to_logical(self, delta: tuple[float, float]) -> tuple[float, float]:
        """Convert a physical-space delta into logical (virtual) units."""
        logical_w, logical_h = self.logical_size
        rect_w, rect_h = self.rect.width, self.rect.height
        if rect_w <= 0 or rect_h <= 0:
            return (float(delta[0]), float(delta[1]))
        return (
            float(delta[0]) * logical_w / rect_w,
            float(delta[1]) * logical_h / rect_h,
        )

    def _scaled_canvas(self) -> Surface:
        """The backing canvas scaled to the current draw rect.

        The backing is at the logical (virtual) size while the rect is in
        physical pixels; blit the canvas scaled so the virtual drawing fills
        the physical rect. At display scale 1.0 the two sizes match and the
        backing is returned unscaled (byte-identical to the unscaled path).
        Window render zoom composes on top: a zoomed window temporarily scales
        this control's rect, and the buffer is fitted to it the same way.
        """
        target = (max(1, int(self.rect.width)), max(1, int(self.rect.height)))
        self._ensure_canvas_size()
        assert self._canvas_view is not None
        source = self._canvas_view
        if target == self.logical_size:
            return source
        cached = getattr(self, "_scaled_canvas_cache", None)
        if cached is not None and cached[0] == target and cached[1] == self._canvas_revision:
            return cached[2]
        from pygame.transform import smoothscale

        scaled = smoothscale(source, target)
        self._scaled_canvas_cache = (target, self._canvas_revision, scaled)
        return scaled

    def draw(self, surface: Surface, theme: "ColorTheme") -> None:
        self._ensure_canvas_size()
        factory = theme.graphics_factory
        visual_size = (self.rect.width, self.rect.height)
        if self._visuals is None or self._visual_size != visual_size:
            self._visuals = factory.build_frame_visuals(self.rect)
            self._visual_size = visual_size
        selected = factory.resolve_visual_state(
            self._visuals,
            visible=self.visible,
            enabled=self.enabled,
            armed=False,
            hovered=False,
        )
        surface.blit(selected, self.rect)
        surface.blit(self._scaled_canvas(), self.rect)
