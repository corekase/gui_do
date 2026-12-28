from pathlib import Path
import pygame
from typing import TYPE_CHECKING
from pygame import Rect
from ...app.error_handling import io_error

from ..base.ui_node import UiNode

if TYPE_CHECKING:
    from ...theme.color_theme import ColorTheme


class ImageControl(UiNode):
    """Image control with optional scaling and disabled-state rendering."""

    def __init__(self, control_id: str, rect: Rect, image_path: str | Path | pygame.Surface, scale: bool = True) -> None:
        super().__init__(control_id, rect)
        self.image_path = image_path
        self.scale = bool(scale)
        self._base_image = self._load_image(image_path)
        self._scaled_image: pygame.Surface | None = None
        self._scaled_size: tuple[int, int] | None = None
        self._disabled_image: pygame.Surface | None = None
        self._disabled_size: tuple[int, int] | None = None

    @staticmethod
    def _resolve_image_path(image_path: str | Path) -> Path:
        candidate = Path(image_path)
        if candidate.is_absolute():
            return candidate
        return Path.cwd() / candidate

    @classmethod
    def _load_image(cls, image_path: str | Path | pygame.Surface) -> pygame.Surface:
        if isinstance(image_path, pygame.Surface):
            # `convert_alpha` needs a live display. A caller-supplied surface is
            # already usable (and a copy keeps the caller's bitmap independent of
            # the control), so headless construction works instead of raising.
            if pygame.display.get_surface() is None:
                return image_path.copy()
            return image_path.convert_alpha()
        resolved = cls._resolve_image_path(image_path)
        try:
            return pygame.image.load(str(resolved)).convert_alpha()
        except Exception as exc:
            raise io_error(
                "failed to load image control bitmap",
                subsystem="gui.controls",
                operation="ImageControl._load_image",
                cause=exc,
                path=str(resolved),
                exc_type=ValueError,
                details={"image_path": str(image_path)},
                source_skip_frames=1,
            ) from exc

    def _get_render_image(self) -> pygame.Surface:
        if not self.scale:
            return self._base_image
        target_size = self.rect.size
        if self._scaled_image is None or self._scaled_size != target_size:
            self._scaled_image = pygame.transform.smoothscale(self._base_image, target_size)
            self._scaled_size = target_size
            self._disabled_image = None
            self._disabled_size = None
        return self._scaled_image

    def set_image(self, image_path: str | Path | pygame.Surface) -> None:
        self.image_path = image_path
        self._base_image = self._load_image(image_path)
        self._scaled_image = None
        self._scaled_size = None
        self._disabled_image = None
        self._disabled_size = None
        self.invalidate()

    def draw(self, surface: pygame.Surface, theme: "ColorTheme") -> None:
        if not self.visible:
            return
        image = self._get_render_image()
        if self.enabled:
            surface.blit(image, self.rect)
            return
        if self._disabled_image is None or self._disabled_size != image.get_size():
            self._disabled_image = theme.graphics_factory.build_disabled_bitmap(image)
            self._disabled_size = image.get_size()
        surface.blit(self._disabled_image, self.rect)
