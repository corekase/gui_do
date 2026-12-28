"""TabControl — tabbed container with a tab bar and swappable content panel."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import TYPE_CHECKING
from collections.abc import Callable

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ..base.ui_node import UiNode
from ...theme.design_metrics import measure_text_width, resolve_design_size
from ..base._hit_space import display_scale, draw_ratio, to_drawn_space

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme
    from ...theme.font_manager import _FontInstance

# Design (natural) pixels: the tab strip resolves both through the theme's
# graphics factory for the draw ratio, so a render-zoomed window shrinks the bar
# with the rest of its subtree.
_TAB_H = 32       # height of one tab bar row
_TAB_PAD_H = 12   # horizontal padding per tab label
_TEXT_CACHE_LIMIT = 128


@dataclass
class TabItem:
    """Descriptor for a single tab within a :class:`TabControl`.

    ``key``   — unique identifier for this tab (used with :meth:`TabControl.select`).
    ``label`` — display text shown in the tab strip.
    ``content`` — optional :class:`UiNode` to display in the content area when active.
    ``enabled`` — when ``False`` the tab strip button is greyed out and not clickable.
    """

    key: str
    label: str
    content: UiNode | None = None
    enabled: bool = True


class TabControl(UiNode):
    """Tabbed container control.

    Renders a horizontal strip of tab buttons at the top and a content panel
    below.  Selecting a tab fires ``on_change(key)`` and swaps the visible
    content node.  The tab strip can optionally be inset from the left/right
    edges to accommodate window frame borders or other layout constraints.

    Usage::

        panel_a = PanelControl("panel_a", Rect(0, 0, 400, 300))
        panel_b = PanelControl("panel_b", Rect(0, 0, 400, 300))
        tabs = TabControl(
            "tabs", Rect(10, 10, 400, 340),
            items=[
                TabItem("a", "Alpha", panel_a),
                TabItem("b", "Beta",  panel_b),
            ],
            on_change=lambda key: print("selected", key),
            horizontal_padding=2,  # Inset tabs by 2px on each side
        )
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        items: list[TabItem] | None = None,
        selected_key: str | None = None,
        on_change: Callable[[str], None] | None = None,
        font_role: str = "body",
        font_size: int | None = None,
        horizontal_padding: int = 0,
    ) -> None:
        super().__init__(control_id, rect)
        self._items: list[TabItem] = list(items or [])
        self._on_change = on_change
        self._font_role = str(font_role)
        self._font_size: int | None = None if font_size is None else max(6, int(font_size))
        self._horizontal_padding: int = max(0, int(horizontal_padding))
        self.tab_index = 0  # the whole control is keyboard-navigable

        # Determine initial selection
        self._selected_key: str | None = None
        self._selected_item: TabItem | None = None
        if self._items:
            self._selected_key = self._items[0].key
            self._selected_item = self._items[0]
        if selected_key is not None:
            for item in self._items:
                if item.key == selected_key:
                    self._selected_key = selected_key
                    self._selected_item = item
                    break

        # Track tab rows so hit-testing and content geometry stay in the same
        # rect space as the last draw.
        self._tab_rects: list[Rect] = []
        self._tab_rows: int = 1
        self._tab_row_height_px: int = _TAB_H
        # Space the last draw produced its rects in (see _hit_geometry).
        self._tab_drawn_zoom: float = 1.0
        self._tab_drawn_rect: Rect | None = None
        self._text_cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()

        # Mount tracking

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def selected_key(self) -> str | None:
        """The key of the currently selected tab, or *None* if empty."""
        return self._selected_key

    def select(self, key: str) -> bool:
        """Programmatically select a tab by key.

        Returns ``True`` if the key was found and the selection changed.
        """
        for item in self._items:
            if item.key == key and item.enabled:
                if self._selected_key != key:
                    self._selected_key = key
                    self._selected_item = item
                    self.invalidate()
                    if self._on_change is not None:
                        self._on_change(key)
                return True
        return False

    def add_item(self, item: TabItem) -> None:
        """Append a :class:`TabItem` at the end of the tab strip."""
        self._items.append(item)
        if self._selected_key is None and item.enabled:
            self._selected_key = item.key
            self._selected_item = item
        self.invalidate()

    def remove_item(self, key: str) -> bool:
        """Remove the tab with the given key.  Returns ``True`` if found."""
        for i, item in enumerate(self._items):
            if item.key == key:
                self._items.pop(i)
                if self._selected_key == key:
                    # Advance to next enabled tab
                    self._selected_key = None
                    self._selected_item = None
                    for candidate in self._items:
                        if candidate.enabled:
                            self._selected_key = candidate.key
                            self._selected_item = candidate
                            break
                    if self._on_change is not None and self._selected_key is not None:
                        self._on_change(self._selected_key)
                self.invalidate()
                return True
        return False

    def items(self) -> list[TabItem]:
        """Return a copy of the tab item list."""
        return list(self._items)

    def accepts_focus(self) -> bool:
        return self.tab_index >= 0

    def accepts_mouse_focus(self) -> bool:
        return True

    # ------------------------------------------------------------------
    # Layout helpers
    # ------------------------------------------------------------------

    _FONT_SCALE: float = 1.0   # 16/16 — body-size tab labels

    def _tab_metrics(self, theme: ColorTheme | None = None) -> tuple[int, int]:
        """(row height, label padding) for the space ``self.rect`` is currently in.

        ``theme=None`` means window (design) space: event dispatch hands this
        control a point in window space, so no ratio may be applied. A theme
        resolves the design constants through its graphics factory for the draw
        that theme belongs to.
        """
        if theme is None:
            return _TAB_H, _TAB_PAD_H
        return resolve_design_size(theme, _TAB_H), resolve_design_size(theme, _TAB_PAD_H)

    def _tab_strip_h(self) -> int:
        """Height of the strip in **window space** — what hit-testing uses.

        A render-zoomed draw temporarily scales this control's rect, so the drawn
        strip height comes from :meth:`_tab_layout` for that draw instead; this
        value always describes the rect space events arrive in.
        """
        row_h, _pad_h = self._tab_metrics()
        _rects, rows = self._tab_layout()
        return max(1, min(row_h * rows, int(self.rect.height)))

    def _content_rect(self, strip_h: int | None = None) -> Rect:
        height = self._tab_strip_h() if strip_h is None else int(strip_h)
        return Rect(self.rect.left, self.rect.top + height, self.rect.width, max(0, self.rect.height - height))

    def _get_cached_text_surface(self, font: _FontInstance, cache_key: tuple, label: str, color: tuple[int, int, int]) -> pygame.Surface:
        surface = self._text_cache.get(cache_key)
        if surface is not None:
            self._text_cache.move_to_end(cache_key)
            return surface
        surface = font.render(label, True, color)
        self._text_cache[cache_key] = surface
        if len(self._text_cache) > _TEXT_CACHE_LIMIT:
            self._text_cache.popitem(last=False)
        return surface

    def _tab_layout(self, theme: ColorTheme | None = None) -> tuple[list[Rect], int]:
        """Tab rects and row count, laid out in the rect space of ``self.rect``.

        The layout is derived on demand for the space at hand rather than cached
        across draws: a render-zoomed window re-places this control's rect for the
        duration of a draw and restores it afterwards, so rects produced during a
        draw describe canvas space and must never be compared with an event point,
        which the window maps into window space.
        """
        row_h, pad_h = self._tab_metrics(theme)
        rects: list[Rect] = []
        strip_left = self.rect.left + self._horizontal_padding
        # Float: tab widths are measured floats; x accumulates them (Rect truncates).
        x: float = strip_left
        y = self.rect.top
        right_padding = max(0, self._horizontal_padding - 1) if self._horizontal_padding > 0 else 0
        max_x = self.rect.right - right_padding
        font = None
        font_size = int(self._font_size) if self._font_size is not None else max(1, _TAB_H // 2)
        if theme is not None:
            font_size = (
                resolve_design_size(theme, self._font_size)
                if self._font_size is not None
                else theme.fonts.scaled_size(self._FONT_SCALE)
            )
            font = theme.fonts.font_instance(self._font_role, size=font_size)
        def _label_width(label: str) -> float:
            return measure_text_width(font, label, font_size)

        for item in self._items:
            tab_w = _label_width(item.label) + pad_h * 2
            # Wrap to next row if this tab would overflow the right edge
            if x + tab_w > max_x and x > strip_left:
                x = strip_left
                y += row_h
                if rects and y + row_h > self.rect.bottom:
                    # No room for another row inside this control's own rect.
                    break
            rects.append(Rect(x, y, tab_w, row_h))
            x += tab_w
        rows = 1
        if rects:
            rows = max(1, (rects[-1].top - self.rect.top) // max(1, row_h) + 1)
        return rects, rows

    # ------------------------------------------------------------------
    # Event handling
    # ------------------------------------------------------------------

    def _hit_geometry(self, pos: tuple[int, int]) -> tuple[list[Rect], Rect, tuple[int, int]]:
        """``(tab rects, strip rect, point)`` for hit-testing *pos*.

        The layout the last draw produced is what the user sees, so that is the
        geometry a click must match. A render-zoomed draw leaves it in the window's
        canvas space, and the window transform converts the window-space event point
        into that same space — the one conversion, through the one authority. When
        nothing has been drawn at the zoom now in effect, the geometry is re-derived
        in window space instead.
        """
        drawn_rect = self._tab_drawn_rect
        point = to_drawn_space(self, pos, self._tab_drawn_zoom)
        if self._tab_rects and drawn_rect is not None and point is not None:
            row_h = int(self._tab_row_height_px)
            strip_h = max(1, min(row_h * max(1, int(self._tab_rows)), int(drawn_rect.height)))
            strip_rect = Rect(
                drawn_rect.left + self._horizontal_padding,
                drawn_rect.top,
                max(1, drawn_rect.width - self._horizontal_padding),
                strip_h,
            )
            return list(self._tab_rects), strip_rect, point

        tab_rects, rows = self._tab_layout()
        row_h, _pad_h = self._tab_metrics()
        right_padding = max(0, self._horizontal_padding - 1) if self._horizontal_padding > 0 else 0
        strip_rect = Rect(
            self.rect.left + self._horizontal_padding,
            self.rect.top,
            max(1, self.rect.width - self._horizontal_padding - right_padding),
            max(1, min(row_h * rows, int(self.rect.height))),
        )
        return tab_rects, strip_rect, (int(pos[0]), int(pos[1]))

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if not self.visible or not self.enabled:
            return False

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1:
            pos = event.pos
            if pos is None:
                return False
            # Hit-test against the geometry that was actually drawn: the click must
            # land on the tab the user sees, whatever ratio the draw used.
            tab_rects, tab_strip_rect, point = self._hit_geometry(pos)
            if tab_strip_rect.collidepoint(point):
                for i, tab_rect in enumerate(tab_rects):
                    if tab_rect.collidepoint(point) and i < len(self._items):
                        item = self._items[i]
                        if item.enabled and self._selected_key != item.key:
                            self._selected_key = item.key
                            self.invalidate()
                            if self._on_change is not None:
                                self._on_change(item.key)
                        return True
                return True  # consumed even if no tab hit (inside bar area)

        # Keyboard navigation within focused control
        if event.kind == EventType.KEY_DOWN and self._focused:
            key = event.key
            if key in (pygame.K_LEFT, pygame.K_RIGHT):
                enabled_keys = [it.key for it in self._items if it.enabled]
                if not enabled_keys:
                    return True
                try:
                    idx = enabled_keys.index(self._selected_key or "")
                except ValueError:
                    idx = 0
                if key == pygame.K_LEFT:
                    idx = max(0, idx - 1)
                else:
                    idx = min(len(enabled_keys) - 1, idx + 1)
                new_key = enabled_keys[idx]
                if new_key != self._selected_key:
                    self._selected_key = new_key
                    self.invalidate()
                    if self._on_change is not None:
                        self._on_change(new_key)
                return True

        return False

    def capture_state(self) -> dict:  # type: ignore[override]
        """Return the currently active tab key."""
        return {"selected_key": self.selected_key}

    def restore_state(self, state: dict) -> None:  # type: ignore[override]
        """Restore the active tab from a captured state dict."""
        key = state.get("selected_key")
        if key is not None:
            self.select(str(key))

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        r = self.rect
        tab_rects, rows = self._tab_layout(theme)
        # Rects for the draw space only; event hit-testing re-derives them in
        # window space (see _tab_layout) and must never read these.
        self._tab_rects = tab_rects
        # Window render zoom, the authority ``to_drawn_space`` compares against;
        # the theme's draw ratio would mismatch at scene level whenever the
        # display scale is != 1 and every press fell back to design geometry.
        self._tab_drawn_zoom = display_scale(self)
        self._tab_drawn_rect = Rect(r)
        self._tab_rows = rows
        row_h, _pad_h = self._tab_metrics(theme)
        # Hairline borders resolve through the draw ratio: a 1px design border
        # stays 1 physical px at 4K while every metric around it doubles.
        border_ratio = draw_ratio(theme)
        border_w = max(1, round(1 * border_ratio))
        selected_border_w = max(2, round(2 * border_ratio))
        self._tab_row_height_px = tab_rects[0].height if tab_rects else row_h
        strip_h = max(1, min(self._tab_row_height_px * rows, r.height))

        # Draw tab strip background (all rows)
        strip_rect = Rect(r.left + 1, r.top, max(1, r.width - 3), strip_h)
        pygame.draw.rect(surface, theme.dark, strip_rect)

        # Draw tab buttons
        font_size = (
            resolve_design_size(theme, self._font_size)
            if self._font_size is not None
            else theme.fonts.scaled_size(self._FONT_SCALE)
        )
        font = theme.fonts.font_instance(self._font_role, size=font_size)
        for i, item in enumerate(self._items):
            tab_rect = tab_rects[i] if i < len(tab_rects) else None
            if tab_rect is None:
                continue
            is_selected = item.key == self._selected_key
            is_enabled = item.enabled
            if is_selected:
                tab_bg = theme.background
                pygame.draw.rect(surface, tab_bg, tab_rect)
            tab_color = theme.text if is_enabled else theme.medium
            cache_key = (self._font_role, font_size, item.label, tab_color)
            label_surf = self._get_cached_text_surface(font, cache_key, item.label, tab_color)
            lw, lh = label_surf.get_size()
            lx = tab_rect.left + (tab_rect.width - lw) // 2
            ly = tab_rect.top + (tab_rect.height - lh) // 2
            surface.blit(label_surf, (lx, ly))
            # Bottom border — drawn at bottom - width so the resolved line stays
            # inside the tab (pygame even widths extend downward from y).
            if is_selected:
                pygame.draw.line(surface, theme.background, (tab_rect.left, tab_rect.bottom - selected_border_w), (tab_rect.right - 1, tab_rect.bottom - 1), selected_border_w)
            else:
                pygame.draw.line(surface, theme.medium, (tab_rect.left, tab_rect.bottom - border_w), (tab_rect.right - 1, tab_rect.bottom - 1), border_w)

        # Draw content area
        content_rect = self._content_rect(strip_h)
        pygame.draw.rect(surface, theme.background, content_rect)

        # Draw active content node
        selected_content: UiNode | None = self._selected_item.content if self._selected_item is not None else None
        if selected_content is not None and selected_content.visible:
            # Position content node within content area
            selected_content.rect.topleft = (content_rect.left, content_rect.top)
            selected_content.draw(surface, theme)

        # Outer border
        pygame.draw.rect(surface, theme.medium, r, border_w)

    def update(self, dt_seconds: float) -> None:
        """Forward updates to the active content node."""
        for item in self._items:
            if item.key == self._selected_key and item.content is not None:
                item.content.update(dt_seconds)
