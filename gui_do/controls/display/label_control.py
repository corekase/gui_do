from pygame import Rect
from typing import TYPE_CHECKING
from time import perf_counter

from ...app.first_frame_profiler import first_frame_profiler
from ..base.ui_node import UiNode
from ...app.error_handling import logical_error
from ...theme.design_metrics import resolve_design_size

if TYPE_CHECKING:
    import pygame
    from ...theme.color_theme import ColorTheme


class LabelControl(UiNode):
    """Simple text label control."""

    _VALID_ALIGNS = ("left", "center", "right")
    _FONT_SCALE: float = 1.0   # 16/16 — body-size label text

    def __init__(self, control_id: str, rect: Rect, text: str, align: str = "left") -> None:
        super().__init__(control_id, rect)
        self._text = str(text)
        self._font_role = "body"
        self._font_size: int | None = None
        if align not in self._VALID_ALIGNS:
            raise logical_error(f"align must be one of {self._VALID_ALIGNS!r}, got {align!r}", subsystem="gui.controls", operation="LabelControl.__init__", source_skip_frames=1)
        self._align = align
        self._rendered_surface: pygame.Surface | None = None
        self._render_key: tuple | None = None

    def accepts_mouse_focus(self) -> bool:
        """Labels are informational and should not steal focus on mouse clicks."""
        return False

    @property
    def text(self) -> str:
        return self._text

    @text.setter
    def text(self, value: str) -> None:
        next_text = str(value)
        if self._text == next_text:
            return
        self._text = next_text
        self.invalidate()

    @property
    def font_role(self) -> str:
        return self._font_role

    @font_role.setter
    def font_role(self, value: str) -> None:
        next_role = str(value).strip()
        if not next_role:
            raise logical_error("font_role must be a non-empty string", subsystem="gui.controls", operation="LabelControl.font_role", source_skip_frames=1)
        if self._font_role == next_role:
            return
        self._font_role = next_role
        self.invalidate()

    @property
    def font_size(self) -> int | None:
        return self._font_size

    @font_size.setter
    def font_size(self, value: int) -> None:
        next_size = max(1, int(value))
        if self._font_size == next_size:
            return
        self._font_size = next_size
        self.invalidate()

    @property
    def align(self) -> str:
        return self._align

    @align.setter
    def align(self, value: str) -> None:
        if value not in self._VALID_ALIGNS:
            raise logical_error(f"align must be one of {self._VALID_ALIGNS!r}, got {value!r}", subsystem="gui.controls", operation="LabelControl.align", source_skip_frames=1)
        if self._align == value:
            return
        self._align = value
        self.invalidate()

    def preferred_size(self, available_width: int = -1, available_height: int = -1) -> "tuple[int, int]":  # type: ignore[override]
        """Return the rendered text size as the natural label size.

        Uses the cached rendered surface when available; falls back to the
        current ``rect`` size when no surface has been rendered yet (i.e.
        before the first draw pass).
        """
        if self._rendered_surface is not None:
            rw, rh = self._rendered_surface.get_size()
            return (rw, rh)
        return (self.rect.width, self.rect.height)

    def draw(self, surface: "pygame.Surface", theme: "ColorTheme") -> None:
        colour = theme.text if self.enabled else theme.medium
        font_revision = theme.fonts.revision
        fs = (
            resolve_design_size(theme, self._font_size)
            if self._font_size is not None
            else theme.fonts.scaled_size(self._FONT_SCALE)
        )
        render_key = (self._text, self._font_role, fs, colour, font_revision)
        rendered = self._rendered_surface
        if self._render_key != render_key or rendered is None:
            start = perf_counter()
            rendered = theme.render_text(
                self._text, role=self._font_role, size=fs, color=colour
            )
            self._rendered_surface = rendered
            self._render_key = render_key
            first_frame_profiler().record_once(
                "control.first_draw",
                f"label:{self.control_id}",
                (perf_counter() - start) * 1000.0,
                detail=f"role={self._font_role} size={fs}",
            )
        rw, rh = rendered.get_size()
        y = self.rect.top + max(0, (self.rect.height - rh) // 2)
        if self._align == "center":
            x = self.rect.left + max(0, (self.rect.width - rw) // 2)
        elif self._align == "right":
            x = self.rect.right - rw
        else:
            x = self.rect.left
        surface.blit(rendered, (x, y))
