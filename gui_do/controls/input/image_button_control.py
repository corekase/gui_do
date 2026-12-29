from __future__ import annotations

from typing import Protocol, TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ...events.gui_event import GuiEvent
from ..base._hover_press_control_base import _HoverPressControlBase
from ...graphics.built_in_factory import InteractiveVisuals
from ...app.error_handling import logical_error

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme


class _BitmapFactory(Protocol):
    """Minimal bitmap-factory surface :meth:`ImageButtonControl.set_bitmaps` needs.

    The built-in graphics factory (instance methods) and the local fallback
    (static methods) both satisfy this interface structurally.
    """

    def build_disabled_bitmap(self, bitmap: pygame.Surface) -> pygame.Surface: ...
    def build_hidden_bitmap(self, size: tuple[int, int]) -> pygame.Surface: ...


class ImageButtonControl(_HoverPressControlBase):
    """Button-like control that renders state-specific bitmap surfaces."""

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        idle_bitmap: pygame.Surface,
        hover_bitmap: pygame.Surface,
        armed_bitmap: pygame.Surface,
        on_click: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(control_id, rect)
        self.on_click = on_click
        self._visuals: InteractiveVisuals | None = None
        self._visual_size = (0, 0)
        self.set_bitmaps(idle_bitmap, hover_bitmap, armed_bitmap)

    def _invoke_click(self) -> None:
        if self.on_click is not None:
            self.on_click()

    def set_on_click(self, callback: Callable[[], None] | None) -> None:
        if callback is not None and not callable(callback):
            raise logical_error("on_click callback must be callable or None", subsystem="gui.controls", operation="ImageButtonControl.set_on_click", source_skip_frames=1)
        self.on_click = callback

    @staticmethod
    def _validate_bitmap(bitmap: pygame.Surface, name: str) -> pygame.Surface:
        if not isinstance(bitmap, pygame.Surface):
            raise logical_error(f"{name} must be a pygame.Surface", subsystem="gui.controls", operation="ImageButtonControl.set_bitmaps", source_skip_frames=1)
        return bitmap.copy()

    def set_bitmaps(
        self,
        idle_bitmap: pygame.Surface,
        hover_bitmap: pygame.Surface,
        armed_bitmap: pygame.Surface,
        *,
        factory: _BitmapFactory | None = None,
    ) -> None:
        idle = self._validate_bitmap(idle_bitmap, "idle_bitmap")
        hover = self._validate_bitmap(hover_bitmap, "hover_bitmap")
        armed = self._validate_bitmap(armed_bitmap, "armed_bitmap")
        if hover.get_size() != idle.get_size() or armed.get_size() != idle.get_size():
            raise logical_error(
                "idle/hover/armed bitmaps must have matching sizes",
                subsystem="gui.controls",
                operation="ImageButtonControl.set_bitmaps",
                source_skip_frames=1,
            )

        disabled_factory = factory
        if disabled_factory is None:
            class _FallbackFactory:
                @staticmethod
                def build_disabled_bitmap(bitmap: pygame.Surface) -> pygame.Surface:
                    out = bitmap.copy()
                    out.fill((160, 160, 160, 255), special_flags=pygame.BLEND_RGBA_MULT)
                    return out

                @staticmethod
                def build_hidden_bitmap(size: tuple[int, int]) -> pygame.Surface:
                    return pygame.Surface(size, pygame.SRCALPHA)

            disabled_factory = _FallbackFactory()

        disabled = disabled_factory.build_disabled_bitmap(idle)
        disabled_armed = disabled_factory.build_disabled_bitmap(armed)
        hidden = disabled_factory.build_hidden_bitmap(idle.get_size())
        self._visuals = InteractiveVisuals(
            idle=idle,
            hover=hover,
            armed=armed,
            disabled=disabled,
            disabled_armed=disabled_armed,
            hidden=hidden,
            hit_rect=Rect(0, 0, idle.get_width(), idle.get_height()),
        )
        self._visual_size = idle.get_size()
        self.invalidate()

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if not self.visible or not self.enabled:
            self.hovered = False
            self.pressed = False
            return False

        raw = event.pos
        if isinstance(raw, tuple) and len(raw) == 2:
            is_hover = bool(self.rect.collidepoint(raw))
            self.hovered = is_hover
        else:
            is_hover = False

        if event.is_mouse_down(1) and is_hover:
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

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        if self._visuals is None:
            return
        selected = theme.graphics_factory.resolve_visual_state(
            self._visuals,
            visible=self.visible,
            enabled=self.enabled,
            armed=self.pressed and self.hovered,
            hovered=self.hovered,
        )
        target = (max(1, int(self.rect.width)), max(1, int(self.rect.height)))
        if selected.get_size() != target:
            # Render zoom shrinks the rect but not the supplied asset: present the
            # bitmap at the drawn size instead of clipping it.
            if getattr(self, "_scaled_bitmap_key", None) != (id(selected), target):
                from pygame.transform import smoothscale

                self._scaled_bitmap = smoothscale(selected, target)
                self._scaled_bitmap_key = (id(selected), target)
            selected = self._scaled_bitmap
        surface.blit(selected, self.rect)
