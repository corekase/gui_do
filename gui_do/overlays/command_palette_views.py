"""Command palette views: overlay panel, list view, row rendering, color helpers."""
from __future__ import annotations

from typing import TYPE_CHECKING

import pygame
from pygame import Rect

from ..controls.base._hit_space import draw_ratio
from ..controls.composite.overlay_panel_control import OverlayPanelControl
from ..controls.data.list_view_control import ListItem, ListViewControl
from ..events.gui_event import EventType
from ..graphics.built_in_definitions import BUILT_IN_COLOURS
from .command_palette_models import CommandEntry

if TYPE_CHECKING:
    from collections.abc import Callable

    from ..app.gui_application import GuiApplication
    from ..events.gui_event import GuiEvent
    from ..graphics.built_in_factory import InteractiveVisuals
    from ..theme.color_theme import Theme
    from ..theme.font_manager import _FontInstance

_PAD = 6
_ROW_H = 28
_MAX_VISIBLE_ROWS = 10


def _resolved_none_color(theme: Theme) -> tuple[int, int, int] | tuple[int, int, int, int]:
    def _valid_color(value: object) -> bool:
        if not isinstance(value, (tuple, list)):
            return False
        if len(value) not in (3, 4):
            return False
        return all(isinstance(component, int) and 0 <= component <= 255 for component in value)

    none_color = getattr(theme, "none", None)
    if none_color is not None and _valid_color(none_color):
        return tuple(none_color)
    shadow_color = getattr(theme, "shadow", None)
    if shadow_color is not None and _valid_color(shadow_color):
        return tuple(shadow_color)
    return (0, 0, 0)


def _resolved_highlight_color(theme: Theme) -> tuple[int, int, int] | tuple[int, int, int, int]:
    highlight_color = getattr(theme, "highlight", None)
    if (
        isinstance(highlight_color, (tuple, list))
        and len(highlight_color) in (3, 4)
        and all(
            isinstance(component, int) and 0 <= component <= 255 for component in highlight_color
        )
    ):
        return tuple(highlight_color)
    return BUILT_IN_COLOURS["highlight"]


class _CommandPalettePanel(OverlayPanelControl):
    """Overlay panel that manages wheel-scroll and keyboard navigation within palette semantics."""

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        *,
        listview: ListViewControl,
        activate_without_close: Callable[[int], bool] | None = None,
    ) -> None:
        super().__init__(control_id, rect)
        self._listview = listview
        self._activate_without_close = activate_without_close

    _POINTER_EVENT_KINDS = frozenset((
        EventType.MOUSE_WHEEL,
        EventType.MOUSE_BUTTON_DOWN,
        EventType.MOUSE_BUTTON_UP,
        EventType.MOUSE_MOTION,
    ))

    def handle_event(
        self, event: GuiEvent, app: GuiApplication, theme: Theme | None = None
    ) -> bool:
        # Wheel: move selected item first; scroll_to_item() in _move_selection_by_wheel
        # ensures the new selection scrolls into view automatically.
        if event.kind == EventType.MOUSE_WHEEL:
            pointer: tuple[int, int] | None = (
                event.pos
                if isinstance(event.pos, tuple) and len(event.pos) == 2
                else app.logical_pointer_pos
            )
            if isinstance(pointer, tuple) and len(pointer) == 2 and self.rect.collidepoint(pointer):
                _move_selection_by_wheel(self._listview, event.wheel_y)
                return True

        # Keyboard navigation: intercept before children so the search TextInput
        # does not consume arrow/confirm keys.
        if event.kind == EventType.KEY_DOWN:
            key = event.key or 0
            # Standard accessibility navigation (ARIA listbox pattern).
            if key == pygame.K_UP:
                _move_selection_by_wheel(self._listview, 1)
                return True
            if key == pygame.K_DOWN:
                _move_selection_by_wheel(self._listview, -1)
                return True
            if key == pygame.K_SPACE:
                idx = self._listview.selected_index
                if 0 <= idx < self._listview.item_count():
                    if callable(self._activate_without_close):
                        self._activate_without_close(idx)
                    else:
                        self._listview.select(idx, scroll_to=False)
                return True
            if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                idx = self._listview.selected_index
                if 0 <= idx < self._listview.item_count():
                    # Calling select() fires the registered _on_select callback,
                    # which executes the command and closes the palette.
                    self._listview.select(idx, scroll_to=False)
                return True

        result = super().handle_event(event, app)

        # Consume all remaining pointer events over the palette panel so they
        # never reach controls rendered beneath the overlay.
        if not result and event.kind in self._POINTER_EVENT_KINDS:
            pointer = (
                event.pos
                if isinstance(event.pos, tuple) and len(event.pos) == 2
                else getattr(app, "logical_pointer_pos", None)
            )
            if isinstance(pointer, tuple) and len(pointer) == 2 and self.rect.collidepoint(pointer):
                return True

        return result

    def draw_screen_phase(
        self, surface: pygame.Surface, theme: Theme, app: GuiApplication | None = None
    ) -> None:
        pygame.draw.rect(surface, theme.medium, self.rect)
        for child in self.children:
            if child.visible:
                child.draw(surface, theme)
        border_color = _resolved_none_color(theme)
        # The border is chrome like the panel itself: resolve its thickness at
        # the theme's draw ratio or a 4K session paints a hairline 1px frame.
        border_w = max(1, round(1 * draw_ratio(theme)))
        pygame.draw.rect(surface, border_color, self.rect, width=border_w)


class _CommandPaletteListView(ListViewControl):
    def __init__(
        self,
        control_id: str,
        rect: Rect,
        items: list[ListItem] | None = None,
        *,
        row_height: int = _ROW_H,
        selected_index: int = -1,
    ) -> None:
        super().__init__(
            control_id, rect, items=items, row_height=row_height, selected_index=selected_index
        )
        self._toggle_visual_cache: dict[tuple, InteractiveVisuals] = {}
        self._scene_visual_cache: dict[tuple, InteractiveVisuals] = {}
        self._draw_font: _FontInstance | None = None
        self._draw_font_size = 0

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        if not self.visible:
            return
        self._refresh_live_command_toggle_entries()
        r = self.rect
        pygame.draw.rect(surface, theme.medium, r)

        # Rows are drawn at the theme's resolved height with the projected
        # scroll offset — the same projection the base list draw and the hit
        # path use, or painted rows disagree with hits at display scale != 1.
        row_h = self._draw_row_height(theme)
        vh = self._viewport_height()
        scroll_draw = 0
        if self._parent_scroll_view() is not None and not self._show_scrollbar:
            first_row = 0
            last_row = len(self._items)
        else:
            scroll_draw = self._scroll_draw_offset(theme, len(self._items), row_h, vh)
            first_row = scroll_draw // row_h
            last_row = min(len(self._items), first_row + vh // row_h + 2)

        # PD-32: the row band must reach the bar exactly as drawn. The base list
        # resolves the bar width through the theme; a raw 12px reservation left
        # the rows overlapping (or gapped against) the bar at display scale != 1.
        content_rect = Rect(r.x, r.y, self._row_draw_width(theme), r.height)

        clip = surface.get_clip()
        surface.set_clip(content_rect.clip(clip) if clip else content_rect)
        selected_border_color = _resolved_highlight_color(theme)
        sel_border_w = max(1, round(1 * draw_ratio(theme)))
        for i in range(first_row, last_row):
            if i >= len(self._items):
                break
            item = self._items[i]
            row_y = r.y + i * row_h - scroll_draw
            row_rect = Rect(content_rect.x, row_y, content_rect.width, row_h)
            entry = item.data
            is_selected = i in self._selected_set

            if is_selected:
                pygame.draw.rect(surface, theme.medium, row_rect)

            if isinstance(entry, CommandEntry) and entry.render_kind == "window_toggle":
                self._draw_window_toggle_row(surface, theme, row_rect, entry)
                if is_selected:
                    pygame.draw.rect(surface, selected_border_color, row_rect, width=sel_border_w)
                continue

            if isinstance(entry, CommandEntry) and entry.render_kind == "command_toggle":
                self._draw_command_toggle_row(surface, theme, row_rect, entry)
                if is_selected:
                    pygame.draw.rect(surface, selected_border_color, row_rect, width=sel_border_w)
                continue

            if isinstance(entry, CommandEntry) and entry.render_kind == "command_button":
                self._draw_command_button_row(surface, theme, row_rect, entry)
                if is_selected:
                    pygame.draw.rect(surface, selected_border_color, row_rect, width=sel_border_w)
                continue

            self._draw_standard_row(surface, theme, row_rect, item, selected=is_selected)
            if is_selected:
                pygame.draw.rect(surface, selected_border_color, row_rect, width=sel_border_w)

        surface.set_clip(clip)

        sb_rect = self._scrollbar_rect(theme)
        handle_rect = self._scrollbar_handle_rect(theme)
        if sb_rect is not None and handle_rect is not None:
            pygame.draw.rect(surface, theme.medium, sb_rect)
            pygame.draw.rect(
                surface,
                theme.medium,
                handle_rect,
                border_radius=max(1, round(2 * draw_ratio(theme))),
            )

    def _refresh_live_command_toggle_entries(self) -> None:
        # Keep command-toggle rows in sync when external keybinds mutate state
        # while the palette remains open.
        for item in self._items:
            entry = getattr(item, "data", None)
            if not isinstance(entry, CommandEntry):
                continue
            if entry.render_kind != "command_toggle":
                continue
            if callable(entry.refresh_after_action):
                try:
                    entry.refresh_after_action(entry)
                except Exception:
                    pass

    def _draw_standard_row(
        self,
        surface: pygame.Surface,
        theme: Theme,
        row_rect: Rect,
        item: ListItem,
        *,
        selected: bool = False,
    ) -> None:
        ratio = draw_ratio(theme)
        entry = item.data
        if isinstance(entry, CommandEntry) and entry.category == "Scenes":
            factory = theme.graphics_factory
            font_revision = factory.font_revision()
            inset = max(1, round(2 * ratio))
            scene_rect = Rect(
                row_rect.x + inset,
                row_rect.y + inset,
                max(1, row_rect.width - 2 * inset),
                max(1, row_rect.height - 2 * inset),
            )
            scene_text = str(entry.title)
            visual_key = (scene_text, scene_rect.width, scene_rect.height, font_revision)
            visuals = self._scene_visual_cache.get(visual_key)
            if visuals is None:
                visuals = factory.build_interactive_visuals(
                    "round", scene_text, scene_rect, font_role="body"
                )
                self._scene_visual_cache[visual_key] = visuals
            selected_surface = factory.resolve_visual_state(
                visuals,
                visible=True,
                enabled=bool(item.enabled),
                armed=False,
                hovered=False,
            )
            surface.blit(selected_surface, scene_rect)
            return

        font_size = max(1, round(18 * ratio))
        if self._draw_font is None or self._draw_font_size != font_size:
            if not hasattr(theme, "fonts"):
                raise RuntimeError(
                    "CommandPaletteManager requires theme with centralized font roles."
                )
            self._draw_font = theme.fonts.font_instance("command_palette.text", size=font_size)
            self._draw_font_size = font_size
        font = self._draw_font
        text_color = theme.text
        if not item.enabled:
            text_color = (text_color[0] >> 1, text_color[1] >> 1, text_color[2] >> 1)
        text_surf = font.render(item.label, True, text_color)
        # Center within the *drawn* row band, not the design row height: the row
        # rect carries the resolved height, the design constant does not.
        surface.blit(
            text_surf,
            (
                row_rect.x + max(1, round(4 * ratio)),
                row_rect.y + max(0, (row_rect.height - text_surf.get_height()) // 2),
            ),
        )

    def _draw_window_toggle_row(
        self, surface: pygame.Surface, theme: Theme, row_rect: Rect, entry: CommandEntry
    ) -> None:
        factory = theme.graphics_factory
        font_revision = factory.font_revision()
        inset = max(1, round(2 * draw_ratio(theme)))
        button_rect = Rect(
            row_rect.x + inset,
            row_rect.y + inset,
            max(1, row_rect.width - 2 * inset),
            max(1, row_rect.height - 2 * inset),
        )
        visual_key = (entry.title, button_rect.width, button_rect.height, font_revision)
        visuals = self._toggle_visual_cache.get(visual_key)
        if visuals is None:
            visuals = factory.build_interactive_visuals(
                "box", entry.title, button_rect, font_role="body"
            )
            self._toggle_visual_cache[visual_key] = visuals
        selected = factory.resolve_visual_state(
            visuals,
            visible=True,
            enabled=True,
            armed=bool(entry.window_visible),
            hovered=False,
        )
        surface.blit(selected, button_rect)

    def _draw_command_toggle_row(
        self, surface: pygame.Surface, theme: Theme, row_rect: Rect, entry: CommandEntry
    ) -> None:
        factory = theme.graphics_factory
        font_revision = factory.font_revision()
        inset = max(1, round(2 * draw_ratio(theme)))
        button_rect = Rect(
            row_rect.x + inset,
            row_rect.y + inset,
            max(1, row_rect.width - 2 * inset),
            max(1, row_rect.height - 2 * inset),
        )
        visual_key = (
            entry.title, button_rect.width, button_rect.height, font_revision, "command_toggle",
        )
        visuals = self._toggle_visual_cache.get(visual_key)
        if visuals is None:
            visuals = factory.build_interactive_visuals(
                "box", entry.title, button_rect, font_role="body"
            )
            self._toggle_visual_cache[visual_key] = visuals
        selected = factory.resolve_visual_state(
            visuals,
            visible=True,
            enabled=True,
            armed=bool(entry.toggle_state),
            hovered=False,
        )
        surface.blit(selected, button_rect)

    def _draw_command_button_row(
        self, surface: pygame.Surface, theme: Theme, row_rect: Rect, entry: CommandEntry
    ) -> None:
        factory = theme.graphics_factory
        font_revision = factory.font_revision()
        inset = max(1, round(2 * draw_ratio(theme)))
        button_rect = Rect(
            row_rect.x + inset,
            row_rect.y + inset,
            max(1, row_rect.width - 2 * inset),
            max(1, row_rect.height - 2 * inset),
        )
        visual_key = (
            entry.title, button_rect.width, button_rect.height, font_revision, "command_button",
        )
        visuals = self._toggle_visual_cache.get(visual_key)
        if visuals is None:
            visuals = factory.build_interactive_visuals(
                "box", entry.title, button_rect, font_role="body"
            )
            self._toggle_visual_cache[visual_key] = visuals
        selected = factory.resolve_visual_state(
            visuals,
            visible=True,
            enabled=True,
            armed=False,
            hovered=False,
        )
        surface.blit(selected, button_rect)


def _move_selection_by_wheel(listview: ListViewControl, delta: float) -> None:
    """Step selection via wheel and clamp to list bounds."""
    if int(delta) == 0:
        return
    count = listview.item_count()
    if count <= 0:
        return
    current = listview.selected_index
    current = max(current, 0)
    target = max(0, min(count - 1, current - int(delta)))
    listview.selected_index = target
    listview.scroll_to_item(target)
