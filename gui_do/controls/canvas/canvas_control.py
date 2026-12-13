from collections import deque
from dataclasses import dataclass
from typing import Deque, Optional
from collections.abc import Callable
from typing import TYPE_CHECKING

from pygame import Rect, Surface

from ...events.gui_event import EventType, GuiEvent
from ..base.ui_node import UiNode

if TYPE_CHECKING:
    from ...theme.color_theme import ColorTheme


@dataclass
class CanvasEventPacket:
    kind: EventType
    pos: tuple | None = None
    local_pos: tuple | None = None
    rel: tuple | None = None
    button: int | None = None
    wheel_delta: int | None = None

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
    """Drawable canvas with internal event queue."""

    def __init__(self, control_id: str, rect: Rect, max_events: int = 256) -> None:
        super().__init__(control_id, rect)
        # Logical (design) size: the canvas always draws in these pixel
        # coordinates, whatever scale the window is rendered at. Presentation
        # scales the finished buffer; input is mapped back by the window.
        self.logical_size: tuple[int, int] = (int(rect.width), int(rect.height))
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
        self._visuals = None
        self._visual_size = None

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
        """Change the canvas' design size (the pixel space it draws in)."""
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

    def handle_event(self, event: GuiEvent, _app, theme=None) -> bool:
        if not self.visible or not self.enabled:
            return False

        self._ensure_canvas_size()

        raw = event.pos
        if not (isinstance(raw, tuple) and len(raw) == 2 and self.rect.collidepoint(raw)):
            return False

        local = (int(raw[0]) - int(self.rect.left), int(raw[1]) - int(self.rect.top))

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

        if len(self._events) >= self._events.maxlen:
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

    def _scaled_canvas(self) -> Surface:
        """The backing canvas scaled to the current draw rect (render zoom).

        A zoomed window draws its subtree with scaled geometry, so this control's
        rect shrinks while the backing surface stays at design size; blit the
        canvas scaled rather than letting it overflow the frame.
        """
        target = (max(1, int(self.rect.width)), max(1, int(self.rect.height)))
        self._ensure_canvas_size()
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
