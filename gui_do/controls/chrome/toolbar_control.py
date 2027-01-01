"""ToolbarControl — horizontal strip of labeled tool buttons with separators."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ..base.ui_node import UiNode
from ...events.gui_event import GuiEvent
from ...theme.design_metrics import measure_text_width
from ..base._hit_space import draw_ratio, to_drawn_space

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import Theme

# Ratios relative to the default font size (typically 16 px).
# All geometry is derived from these at draw/event time so the control
# scales correctly with any custom font configuration.
_FONT_SCALE: float = 1.0          # label text size ratio
_PAD_X_RATIO: float = 0.5         # horizontal padding inside each button
_PAD_Y_RATIO: float = 0.375       # vertical padding inside each button
_SEP_MARGIN_RATIO: float = 0.25   # space on each side of a separator line
_BTN_GAP: int = 2                  # fixed gap between buttons (px, not scaled)
_EDGE_PAD: int = 4                 # left inset before the first item (design px)
_FALLBACK_FONT_SIZE: int = 16      # design default used when no theme is supplied


@dataclass
class ToolbarItem:
    """A single button entry in a ToolbarControl.

    Set ``separator=True`` for a visual divider; all other fields are ignored.
    """
    label: str = ""
    action_id: str = ""
    on_click: Callable[[], None] | None = None
    tooltip: str = ""
    separator: bool = False
    enabled: bool = True


@dataclass(frozen=True)
class _ToolbarItemLayout:
    """Geometry of one toolbar item, in the rect space it was laid out for."""

    rect: Rect | None   # button hit/visual rect; ``None`` for a separator
    sep_x: int | None   # separator line x; ``None`` for a button


class ToolbarControl(UiNode):
    """Horizontal toolbar strip with labeled tool buttons and separators.

    Unlike :class:`MenuStripControl`, a toolbar presents direct-action buttons
    rather than pull-down menus.  Items can be enabled or disabled at runtime
    via :meth:`set_item_enabled`.

    Usage::

        bar = ToolbarControl(
            "toolbar", Rect(0, 0, 800, 32),
            items=[
                ToolbarItem("New", on_click=new_file),
                ToolbarItem("Open", on_click=open_file),
                ToolbarItem(separator=True),
                ToolbarItem("Run", on_click=run_action),
            ],
        )
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        items: list[ToolbarItem] | None = None,
        font_role: str = "body",
        background: bool = True,
    ) -> None:
        super().__init__(control_id, rect)
        self._items: list[ToolbarItem] = list(items or [])
        self._font_role = font_role
        self._background = background
        # Per-item hit rects (populated on draw or layout; separators have empty rects).
        self._hit_rects: list[Rect | None] = []
        self._hovered_index: int = -1
        self._pressed_index: int = -1
        # Space the last draw laid these rects out in (see _index_at).
        self._drawn_zoom: float = 1.0
        self._drawn_rect: Rect | None = None
        self.tab_index = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def items(self) -> list[ToolbarItem]:
        return self._items

    def set_items(self, items: list[ToolbarItem]) -> None:
        """Replace the toolbar item list and invalidate."""
        self._items = list(items)
        self._hit_rects = []
        self._hovered_index = -1
        self._pressed_index = -1
        self.invalidate()

    def set_item_enabled(self, action_id: str, enabled: bool) -> bool:
        """Enable or disable a button by ``action_id``.  Returns True if found."""
        for item in self._items:
            if item.action_id == action_id:
                item.enabled = bool(enabled)
                self.invalidate()
                return True
        return False

    def append_item(self, item: ToolbarItem) -> None:
        self._items.append(item)
        self._hit_rects = []
        self.invalidate()

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def accepts_focus(self) -> bool:
        return self.visible and self.enabled and any(not i.separator for i in self._items)

    def accepts_mouse_focus(self) -> bool:
        return False

    def reconcile_hover(self, wants_hover: bool) -> None:
        if not wants_hover and self._hovered_index != -1:
            self._hovered_index = -1
            self.invalidate()

    def reconcile_press(self, wants_press: bool, app: GuiApplication | None = None) -> None:
        if self._pressed_index != -1 and not wants_press:
            self._pressed_index = -1
            self.invalidate()

    def _on_enabled_changed(self, old_enabled: bool, new_enabled: bool) -> None:
        self._hovered_index = -1
        self._pressed_index = -1
        super()._on_enabled_changed(old_enabled, new_enabled)

    def _on_visibility_changed(self, old_visible: bool, new_visible: bool) -> None:
        self._hovered_index = -1
        self._pressed_index = -1
        super()._on_visibility_changed(old_visible, new_visible)

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: Theme | None = None) -> bool:
        if not self.visible or not self.enabled:
            self._hovered_index = -1
            self._pressed_index = -1
            return False

        pos = event.pos
        if pos is None:
            return False

        if event.is_mouse_motion():
            prev = self._hovered_index
            self._hovered_index = self._index_at(pos, theme)
            if prev != self._hovered_index:
                self.invalidate()
            return self._hovered_index >= 0

        if event.is_mouse_down(1):
            idx = self._index_at(pos, theme)
            if idx >= 0:
                self._pressed_index = idx
                self.invalidate()
                return True
            return False

        if event.is_mouse_up(1):
            prev_pressed = self._pressed_index
            self._pressed_index = -1
            if prev_pressed >= 0:
                self.invalidate()
                idx = self._index_at(pos, theme)
                if idx == prev_pressed:
                    item = self._items[prev_pressed]
                    if item.enabled and item.on_click is not None:
                        item.on_click()
                return True
            return False

        return False

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        r = self.rect
        fonts = theme.fonts
        font_size, pad_x, _sep_pad = self._layout_metrics(theme)
        items_layout = self._item_layout(theme)
        # Draw-space copy for diagnostics only: hit-testing re-derives the layout
        # in the space the event arrives in (see _item_layout). The theme's draw
        # ratio is recorded here so a scaled draw's canvas rects stay diagnosed
        # against the draw; the theme-aware fallback re-derives in event space.
        self._hit_rects = [layout.rect for layout in items_layout]
        self._drawn_zoom = draw_ratio(theme)
        self._drawn_rect = Rect(r)

        if self._background:
            bg = theme.medium if self.enabled else theme.dark
            pygame.draw.rect(surface, bg, r)
        # Bottom border
        pygame.draw.line(surface, theme.dark, (r.left, r.bottom - 1), (r.right - 1, r.bottom - 1))

        for idx, (item, layout) in enumerate(zip(self._items, items_layout)):
            if layout.sep_x is not None:
                line_color = theme.dark if self.enabled else theme.medium
                pygame.draw.line(surface, line_color, (layout.sep_x, r.top + 3), (layout.sep_x, r.bottom - 4))
                continue

            btn_rect = layout.rect
            if btn_rect is None:
                continue
            item_enabled = self.enabled and item.enabled
            is_hovered = idx == self._hovered_index and item_enabled
            is_pressed = idx == self._pressed_index and item_enabled

            if is_pressed:
                pygame.draw.rect(surface, theme.dark, btn_rect)
            elif is_hovered:
                pygame.draw.rect(surface, theme.light, btn_rect)

            if not item_enabled:
                text_color = theme.dark
            elif is_pressed:
                text_color = theme.background
            else:
                text_color = theme.text

            font = fonts.font_instance(self._font_role, size=font_size)
            label_surf = font.render(item.label, True, text_color)
            text_y = r.top + (r.height - label_surf.get_height()) // 2
            surface.blit(label_surf, (btn_rect.left + pad_x, text_y))

        # Focus ring around the entire bar when keyboard-focused
        if self._focused:
            pygame.draw.rect(surface, theme.highlight, r, 2)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _layout_metrics(self, theme: Theme | None = None) -> tuple[int, int, int]:
        """(font size, button padding, separator padding) for ``self.rect``'s space.

        ``theme=None`` means window (design) space: event dispatch maps the pointer
        into window space, so no draw ratio may be applied.
        """
        if theme is None:
            return (
                max(8, round(_FALLBACK_FONT_SIZE * _FONT_SCALE)),
                max(4, round(_FALLBACK_FONT_SIZE * _PAD_X_RATIO)),
                max(2, round(_FALLBACK_FONT_SIZE * _SEP_MARGIN_RATIO)),
            )
        fonts = theme.fonts
        return (
            fonts.scaled_size(_FONT_SCALE),
            max(4, fonts.scaled_size(_PAD_X_RATIO)),
            max(2, fonts.scaled_size(_SEP_MARGIN_RATIO)),
        )

    def _item_layout(self, theme: Theme | None = None) -> list[_ToolbarItemLayout]:
        """Per-item geometry, laid out in the rect space of ``self.rect``.

        The layout is derived on demand rather than cached across draws: a
        render-zoomed window re-places this control's rect for the duration of a
        draw, so rects built during that draw describe canvas space and must never
        be compared with an event point, which the window maps into window space.
        """
        font_size, pad_x, sep_padding = self._layout_metrics(theme)
        font = None
        if theme is not None:
            font = theme.fonts.font_instance(self._font_role, size=font_size)
        layout: list[_ToolbarItemLayout] = []
        x = self.rect.left + _EDGE_PAD
        for item in self._items:
            if item.separator:
                sep_x = x + sep_padding
                layout.append(_ToolbarItemLayout(rect=None, sep_x=sep_x))
                x = sep_x + sep_padding + 1
                continue
            label_w = measure_text_width(font, item.label, font_size)
            btn_w = label_w + pad_x * 2
            layout.append(
                _ToolbarItemLayout(
                    rect=Rect(x, self.rect.top, btn_w, self.rect.height), sep_x=None
                )
            )
            x += btn_w + _BTN_GAP
        return layout

    def _index_at(self, pos: tuple, theme: Theme | None = None) -> int:
        """Index of the item under *pos*, hit-testing the geometry that was drawn."""
        point = to_drawn_space(self, pos, self._drawn_zoom)
        if point is not None and self._hit_rects:
            bounds = self._drawn_rect
            hits = self._hit_rects
        else:
            point = (int(pos[0]), int(pos[1]))
            bounds = self.rect
            hits = [layout.rect for layout in self._item_layout(theme)]
        if bounds is None or not bounds.collidepoint(point):
            return -1
        for idx, hit in enumerate(hits):
            if hit is not None and hit.collidepoint(point):
                item = self._items[idx]
                if not item.separator:
                    return idx
        return -1
