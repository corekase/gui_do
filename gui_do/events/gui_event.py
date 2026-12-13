from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple
from collections.abc import Hashable

import pygame


class EventType(Enum):
    PASS = "pass"
    QUIT = "quit"
    KEY_DOWN = "key_down"
    KEY_UP = "key_up"
    MOUSE_BUTTON_DOWN = "mouse_button_down"
    MOUSE_BUTTON_UP = "mouse_button_up"
    MOUSE_MOTION = "mouse_motion"
    MOUSE_WHEEL = "mouse_wheel"
    TEXT_INPUT = "text_input"
    TEXT_EDITING = "text_editing"


class EventPhase(Enum):
    CAPTURE = "capture"
    TARGET = "target"
    BUBBLE = "bubble"


_PYGAME_KIND_MAP = {
    pygame.QUIT: EventType.QUIT,
    pygame.KEYDOWN: EventType.KEY_DOWN,
    pygame.KEYUP: EventType.KEY_UP,
    pygame.MOUSEBUTTONDOWN: EventType.MOUSE_BUTTON_DOWN,
    pygame.MOUSEBUTTONUP: EventType.MOUSE_BUTTON_UP,
    pygame.MOUSEMOTION: EventType.MOUSE_MOTION,
    pygame.MOUSEWHEEL: EventType.MOUSE_WHEEL,
    pygame.TEXTINPUT: EventType.TEXT_INPUT,
    pygame.TEXTEDITING: EventType.TEXT_EDITING,
}


@dataclass(slots=True)
class GuiEvent:
    """Normalized GUI event shared across the package event pipeline."""

    kind: EventType
    type: int
    key: int | None = None
    pos: tuple[int, int] | None = None
    rel: tuple[int, int] | None = None
    raw_pos: tuple[int, int] | None = None
    raw_rel: tuple[int, int] | None = None
    button: int | None = None
    wheel_x: float = 0.0
    wheel_y: float = 0.0
    mod: int = 0
    text: str | None = None
    control_id: str | None = None
    group: str | None = None
    window: object | None = None
    task_panel: bool = False
    task_id: Hashable | None = None
    error: str | None = None
    source_event: object | None = None
    phase: EventPhase = EventPhase.TARGET
    # Render transform of the window that dispatched this event: controls inside a
    # zoomed window use it instead of walking parents to find their window.
    view_zoom: float = 1.0
    view_origin: tuple[int, int] = (0, 0)
    propagation_stopped: bool = False
    default_prevented: bool = False

    def is_kind(self, *kinds: EventType) -> bool:
        return self.kind in kinds

    def with_phase(self, phase: EventPhase) -> GuiEvent:
        self.phase = phase
        return self

    def stop_propagation(self) -> None:
        self.propagation_stopped = True

    def prevent_default(self) -> None:
        self.default_prevented = True

    def is_quit(self) -> bool:
        """Return True for application-quit events."""
        return self.kind is EventType.QUIT

    def is_key_down(self, key: int | None = None) -> bool:
        if self.kind is not EventType.KEY_DOWN:
            return False
        return key is None or self.key == int(key)

    def is_key_up(self, key: int | None = None) -> bool:
        if self.kind is not EventType.KEY_UP:
            return False
        return key is None or self.key == int(key)

    def is_mouse_down(self, button: int | None = None) -> bool:
        if self.kind is not EventType.MOUSE_BUTTON_DOWN:
            return False
        return button is None or self.button == int(button)

    def is_mouse_up(self, button: int | None = None) -> bool:
        if self.kind is not EventType.MOUSE_BUTTON_UP:
            return False
        return button is None or self.button == int(button)

    def is_mouse_motion(self) -> bool:
        return self.kind is EventType.MOUSE_MOTION

    def is_mouse_wheel(self) -> bool:
        return self.kind is EventType.MOUSE_WHEEL

    def is_left_down(self) -> bool:
        """Return True for a left-button press (equivalent to ``is_mouse_down(1)``)."""
        return self.kind is EventType.MOUSE_BUTTON_DOWN and self.button == 1

    def is_left_up(self) -> bool:
        """Return True for a left-button release (equivalent to ``is_mouse_up(1)``)."""
        return self.kind is EventType.MOUSE_BUTTON_UP and self.button == 1

    def is_right_down(self) -> bool:
        """Return True for a right-button press (equivalent to ``is_mouse_down(3)``)."""
        return self.kind is EventType.MOUSE_BUTTON_DOWN and self.button == 3

    def is_right_up(self) -> bool:
        """Return True for a right-button release (equivalent to ``is_mouse_up(3)``)."""
        return self.kind is EventType.MOUSE_BUTTON_UP and self.button == 3

    def is_middle_down(self) -> bool:
        """Return True for a middle-button press (equivalent to ``is_mouse_down(2)``)."""
        return self.kind is EventType.MOUSE_BUTTON_DOWN and self.button == 2

    def is_middle_up(self) -> bool:
        """Return True for a middle-button release (equivalent to ``is_mouse_up(2)``)."""
        return self.kind is EventType.MOUSE_BUTTON_UP and self.button == 2

    def is_text_event(self) -> bool:
        """Return True for text-input or text-editing events."""
        return self.kind in (EventType.TEXT_INPUT, EventType.TEXT_EDITING)

    def clone(self) -> GuiEvent:
        """Return a shallow copy of this event with an independent propagation state."""
        return dataclasses.replace(self)

    @property
    def wheel_delta(self) -> float:
        return float(self.wheel_y)

    def collides(self, rect) -> bool:
        return self.pos is not None and rect.collidepoint(self.pos)

    @classmethod
    def from_pygame(cls, event, pointer_pos: tuple[int, int] | None = None) -> GuiEvent:
        try:
            event_type = event.type
            payload = event.dict
        except AttributeError as exc:
            raise TypeError("expected pygame event with type and dict fields") from exc
        kind = _PYGAME_KIND_MAP.get(event_type, EventType.PASS)

        pos = payload.get("pos")
        if not (isinstance(pos, tuple) and len(pos) == 2):
            pos = None

        if event_type == pygame.MOUSEWHEEL and pos is None and pointer_pos is not None:
            pos = (int(pointer_pos[0]), int(pointer_pos[1]))

        rel = payload.get("rel")
        if not (isinstance(rel, tuple) and len(rel) == 2):
            rel = None

        key = payload.get("key")
        if key is not None:
            key = int(key)

        mod_raw = payload.get("mod")
        mod = int(mod_raw) if mod_raw is not None else 0

        button = payload.get("button")
        if button is not None:
            button = int(button)

        is_mousewheel = event_type == pygame.MOUSEWHEEL
        wheel_x = 0.0
        wheel_y = 0.0
        if is_mousewheel:
            wheel_x = float(payload.get("x", 0.0) or 0.0)
            wheel_y = float(payload.get("y", 0.0) or 0.0)
            # pygame can expose high-resolution wheel deltas via precise_*.
            # Use them whenever coarse x/y are missing or zero.
            precise_x = payload.get("precise_x", None)
            precise_y = payload.get("precise_y", None)
            if precise_x is not None and wheel_x == 0.0:
                wheel_x = float(precise_x)
            if precise_y is not None and wheel_y == 0.0:
                wheel_y = float(precise_y)
        text = payload.get("text")

        return cls(
            kind=kind,
            type=event_type,
            key=key,
            pos=pos,
            rel=rel,
            button=button,
            wheel_x=wheel_x,
            wheel_y=wheel_y,
            mod=mod,
            text=text,
            source_event=event,
        )
