"""Internal menu-style overlay panel base with shared input and drawing behavior."""
from __future__ import annotations

from typing import TYPE_CHECKING, cast
from collections.abc import Callable

import pygame
from pygame import Rect

from ..controls.base._hit_space import draw_ratio
from ..controls.composite.overlay_panel_control import OverlayPanelControl
from ..events.gui_event import EventType, GuiEvent
from ..graphics.built_in_factory import BuiltInGraphicsFactory
from ..theme.font_manager import _FontInstance

if TYPE_CHECKING:
    from ..app.gui_application import GuiApplication
    from ..theme.color_theme import Theme
    from .context_menu_manager import ContextMenuItem


class _MenuOverlayPanelBase(OverlayPanelControl):
    """Shared interaction and rendering for list-based overlay menus."""

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        items: list[ContextMenuItem],
        on_close: Callable[[], None],
        *,
        item_height: int,
        separator_height: int,
        padding: int,
        text_padding: int,
        min_width: int,
        font_size: int,
    ) -> None:
        super().__init__(control_id, rect, draw_background=False)
        self._items = list(items)
        self._on_close = on_close
        self._item_height = int(item_height)
        self._separator_height = int(separator_height)
        self._padding = int(padding)
        self._text_padding = int(text_padding)
        self._font_size = int(font_size)
        self._hovered_index = -1
        self._keyboard_index = -1
        # cached themed font instance for submenu items
        self._draw_font: _FontInstance | pygame.font.Font | None = None
        self._shadow_surface: pygame.Surface | None = None  # cached shadow Surface
        self._shadow_size: tuple = (0, 0)

    @classmethod
    # Menu-sizing classmethod: the name accidentally collides with the inherited
    # UiNode.measure (LayoutPass alias) — deliberately different contract.
    def measure(  # type: ignore[override]
        cls,
        items: list[ContextMenuItem],
        *,
        item_height: int,
        separator_height: int,
        padding: int,
        text_padding: int,
        min_width: int,
        font_size: int,
        theme: Theme | None = None,
    ) -> tuple[int, int]:
        h = int(padding) * 2
        for item in items:
            h += (
                int(separator_height)
                if bool(getattr(item, "separator", False))
                else int(item_height)
            )
        try:
            font: _FontInstance | pygame.font.Font
            if theme is not None and getattr(theme, "fonts", None) is not None:
                font = theme.fonts.font_instance("title", size=int(font_size))
            else:
                if not pygame.font.get_init():
                    pygame.font.init()
                font = pygame.font.SysFont(None, int(font_size))
            # PD-32: the width insets are design pixels — resolve them through
            # the same draw ratio the panel paints its chrome at, or a 4K menu
            # measures design-sized around resolved rows and clips the text it
            # draws. A themeless measure keeps the design contract (ratio 1.0).
            ratio = draw_ratio(theme)
            pad3 = max(1, round(3 * ratio))
            pad4 = max(1, round(4 * ratio))
            pad5 = max(1, round(5 * ratio))
            pad16 = max(1, round(16 * ratio))
            item_text_padding = int(text_padding) * 2
            widths = []
            for item in items:
                if bool(getattr(item, "separator", False)):
                    continue
                text = str(getattr(item, "label", ""))
                if hasattr(font, "text_size"):
                    label_width = cast(_FontInstance, font).text_size(text)[0]
                else:
                    label_width = cast(pygame.font.Font, font).size(text)[0]
                if bool(getattr(item, "_menu_window_checkbox", False)):
                    # Left inset + checkbox + gap + text + right padding.
                    line_h = int(item_height)
                    checkbox_size = max(1, line_h - pad4)
                    widths.append(pad3 + checkbox_size + pad3 + label_width + pad3)
                elif bool(getattr(item, "_menu_scene_compact", False)):
                    # Left inset + text + end gutter.
                    widths.append(pad3 + label_width + pad5)
                else:
                    widths.append(label_width + item_text_padding + pad16)
            if widths:
                return max(int(min_width), max(widths)), h
        except Exception:
            pass
        return int(min_width), h

    def _item_rects(self) -> list[Rect]:
        rects: list[Rect] = []
        y = self.rect.y + self._padding
        for item in self._items:
            h = (
                self._separator_height
                if bool(getattr(item, "separator", False))
                else self._item_height
            )
            rects.append(Rect(self.rect.x, y, self.rect.width, h))
            y += h
        return rects

    def _hover_index_from_pointer(
        self,
        pointer_pos: tuple[int, int] | None,
        rects: list[Rect],
    ) -> int:
        if not (isinstance(pointer_pos, tuple) and len(pointer_pos) == 2):
            return -1
        for i, r in enumerate(rects):
            if (
                r.collidepoint(pointer_pos)
                and not bool(getattr(self._items[i], "separator", False))
            ):
                return i
        return -1

    def _selectable_indices(self) -> list[int]:
        return [
            i
            for i, item in enumerate(self._items)
            if not bool(getattr(item, "separator", False)) and bool(getattr(item, "enabled", True))
        ]

    def _activate_item(self, index: int) -> None:
        if 0 <= index < len(self._items):
            item = self._items[index]
            if not bool(getattr(item, "separator", False)) and bool(getattr(item, "enabled", True)):
                action = getattr(item, "action", None)
                if callable(action):
                    try:
                        self._on_close()
                        action()
                    except Exception:
                        pass
                    return
        self._on_close()

    def handle_event(
        self,
        event: GuiEvent,
        app: GuiApplication,
        theme: Theme | None = None,
    ) -> bool:
        rects = self._item_rects()

        if event.kind == EventType.MOUSE_MOTION:
            pos = event.pos
            if pos is None:
                return False
            self._hovered_index = -1
            for i, r in enumerate(rects):
                if r.collidepoint(pos) and not bool(getattr(self._items[i], "separator", False)):
                    self._hovered_index = i
                    self._keyboard_index = i
                    break
            self.invalidate()
            return self.rect.collidepoint(pos)

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1:
            pos = event.pos
            if pos is None:
                return False
            for i, r in enumerate(rects):
                if r.collidepoint(pos) and not bool(getattr(self._items[i], "separator", False)):
                    if bool(getattr(self._items[i], "enabled", True)):
                        self._activate_item(i)
                    return True
            return False

        if event.kind == EventType.KEY_DOWN:
            selectable = self._selectable_indices()
            if not selectable:
                return False
            if event.key == pygame.K_DOWN:
                nxt = [i for i in selectable if i > self._keyboard_index]
                self._keyboard_index = nxt[0] if nxt else selectable[0]
                self._hovered_index = self._keyboard_index
                self.invalidate()
                return True
            if event.key == pygame.K_UP:
                prev = [i for i in selectable if i < self._keyboard_index]
                self._keyboard_index = prev[-1] if prev else selectable[-1]
                self._hovered_index = self._keyboard_index
                self.invalidate()
                return True
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                if 0 <= self._keyboard_index < len(self._items):
                    self._activate_item(self._keyboard_index)
                return True

        return False

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        if not self.visible:
            return

        bg = getattr(theme, "panel", (45, 45, 55))
        text_col = theme.text
        disabled_col = (text_col[0] >> 1, text_col[1] >> 1, text_col[2] >> 1)
        hover_col = theme.highlight
        border_col = getattr(theme, "border", (80, 80, 90))

        if self._draw_font is None:
            if hasattr(theme, "fonts") and theme.fonts is not None:
                self._draw_font = theme.fonts.font_instance("title", size=self._font_size)
            else:
                self._draw_font = pygame.font.SysFont(None, self._font_size)
        font = self._draw_font
        graphics_factory = BuiltInGraphicsFactory(theme)

        shadow_size = (self.rect.width, self.rect.height)
        if self._shadow_surface is None or self._shadow_size != shadow_size:
            self._shadow_surface = pygame.Surface(shadow_size, pygame.SRCALPHA)
            self._shadow_surface.fill((0, 0, 0, 75))
            self._shadow_size = shadow_size
        # PD-32: painted chrome is design pixels; resolve it through the draw
        # ratio so a 4K session paints 2x weight (identity keeps the raw values
        # byte-exact). The panel geometry (rows, padding, font size) is already
        # resolved by the caller — only this chrome stayed raw.
        ratio = draw_ratio(theme)
        shadow_offset = max(1, round(3 * ratio))
        border_w = max(1, round(1 * ratio))
        separator_inset = max(1, round(8 * ratio))
        checkbox_pad = max(1, round(4 * ratio))
        inset_3 = max(1, round(3 * ratio))

        surface.blit(
            self._shadow_surface,
            (self.rect.x + shadow_offset, self.rect.y + shadow_offset),
        )

        pygame.draw.rect(surface, bg, self.rect)
        pygame.draw.rect(surface, border_col, self.rect, border_w)

        rects = self._item_rects()
        pointer_pos = None
        app = getattr(self, '_last_app', None)
        if app is not None and hasattr(app, 'logical_pointer_pos'):
            pointer_pos = app.logical_pointer_pos
        else:
            pointer_pos = (0, 0)
        pointer_hovered = self._hover_index_from_pointer(pointer_pos, rects)
        draw_hovered_index = pointer_hovered if pointer_hovered >= 0 else self._hovered_index
        for i, (item, r) in enumerate(zip(self._items, rects)):
            if bool(getattr(item, "separator", False)):
                sy = r.y + r.height // 2
                pygame.draw.line(
                    surface,
                    border_col,
                    (r.x + separator_inset, sy),
                    (r.right - separator_inset, sy),
                )
                continue
            if i == draw_hovered_index:
                pygame.draw.rect(surface, hover_col, r)
            col = text_col if bool(getattr(item, "enabled", True)) else disabled_col
            label = str(getattr(item, "label", ""))
            ts = font.render(label, True, col)
            if bool(getattr(item, "_menu_window_checkbox", False)):
                checkbox_area_size = max(1, int(r.height) - checkbox_pad)
                checkbox_size = max(1, round(checkbox_area_size * 0.85))
                checkbox_area_x = int(r.x) + inset_3
                checkbox_area_y = int(r.y) + (int(r.height) - checkbox_area_size) // 2
                checkbox_x = checkbox_area_x + (checkbox_area_size - checkbox_size) // 2
                checkbox_y = checkbox_area_y + (checkbox_area_size - checkbox_size) // 2
                checkbox_state = "idle"
                if i == draw_hovered_index:
                    checkbox_state = "hover"
                elif bool(getattr(item, "_menu_window_visible", False)):
                    checkbox_state = "armed"
                checkbox_bitmap = graphics_factory.draw_checkbox_bitmap(
                    checkbox_state,
                    checkbox_size,
                )
                surface.blit(checkbox_bitmap, (checkbox_x, checkbox_y))
                text_x = checkbox_area_x + checkbox_area_size + inset_3
                surface.blit(ts, (text_x, r.y + (r.height - ts.get_height()) // 2))
            elif bool(getattr(item, "_menu_scene_compact", False)):
                surface.blit(ts, (int(r.x) + inset_3, r.y + (r.height - ts.get_height()) // 2))
            else:
                surface.blit(
                    ts,
                    (r.x + self._text_padding, r.y + (r.height - ts.get_height()) // 2),
                )
