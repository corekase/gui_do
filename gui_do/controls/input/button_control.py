from typing import Optional
from collections.abc import Callable
from typing import TYPE_CHECKING
from time import perf_counter

import pygame
from pygame import Rect

from ...events.gui_event import GuiEvent
from ...app.first_frame_profiler import first_frame_profiler
from ..base._text_button_control_base import _TextButtonControlBase
from ...app.error_handling import logical_error

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme

# One cached visual set per (look, size, font, ratio); a window that alternates
# between a native and a zoomed draw needs two, so the cap leaves slack.
_VISUAL_CACHE_LIMIT = 8


class ButtonControl(_TextButtonControlBase):
    """Clickable push button control."""

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        text: str,
        on_click: Callable[[], None] | None = None,
        style: str = "box",
        font_role: str = "body",
    ) -> None:
        super().__init__(control_id, rect, font_role=font_role)
        self.text = text
        self.on_click = on_click
        self.style = style

    def _invoke_click(self) -> None:
        if self.on_click is not None:
            self.on_click()

    def set_on_click(self, callback: Callable[[], None] | None) -> None:
        """Replace the click callback at runtime. Pass None to remove it."""
        if callback is not None and not callable(callback):
            raise logical_error("on_click callback must be callable or None", subsystem="gui.controls", operation="ButtonControl.set_on_click", source_skip_frames=1)
        self.on_click = callback

    def handle_event(self, event: GuiEvent, app: "GuiApplication", theme=None) -> bool:
        if not self.visible or not self.enabled:
            self.hovered = False
            self.pressed = False
            self._focus_activation_armed = False
            return False

        raw = event.pos
        has_pointer = isinstance(raw, tuple) and len(raw) == 2
        is_hover = bool(has_pointer and self.rect.collidepoint(raw))
        if has_pointer:
            self.hovered = is_hover
        if event.is_mouse_down(1):
            if is_hover:
                self.pressed = True
                return True
        if event.is_mouse_up(1):
            was_pressed = self.pressed
            self.pressed = False
            if was_pressed and self.hovered:
                self._invoke_click()
                return True
            return was_pressed
        return False

    def draw(self, surface: "pygame.Surface", theme: "ColorTheme") -> None:
        factory = theme.graphics_factory
        font_revision = factory.font_revision()
        # The ratio is part of the key: a per-ratio factory rasterises at that
        # ratio, so a zoomed draw and a native draw of the same button need
        # different bitmaps. Keeping the last few in a small cache stops a window
        # that alternates between the two from re-flood-filling every frame.
        ratio = float(getattr(factory, "scale", 1.0) or 1.0)
        visual_key = (
            self.style,
            self.text,
            self.font_role,
            self.rect.width,
            self.rect.height,
            font_revision,
            round(ratio, 4),
        )
        visuals = self._visuals_cache.get(visual_key)
        if visuals is None:
            start = perf_counter()
            visuals = factory.build_interactive_visuals(
                self.style, self.text, self.rect, font_role=self.font_role
            )
            if len(self._visuals_cache) >= _VISUAL_CACHE_LIMIT:
                self._visuals_cache.clear()
            self._visuals_cache[visual_key] = visuals
            self._visual_key = visual_key
            first_frame_profiler().record_once(
                "control.first_draw",
                f"button:{self.control_id}",
                (perf_counter() - start) * 1000.0,
                detail=f"style={self.style} size={self.rect.width}x{self.rect.height} ratio={ratio:.3f}",
            )
        self._visuals = visuals
        selected = factory.resolve_visual_state(
            self._visuals,
            visible=self.visible,
            enabled=self.enabled,
            armed=(self.pressed and self.hovered) or self._focus_activation_armed,
            hovered=self.hovered,
        )
        surface.blit(selected, self.rect)
