"""DataGridControl — multi-column virtualized table with sorting and keyboard nav."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from collections.abc import Callable

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ..base._hit_space import draw_ratio
from ..base._virtualized_scroll_list_base import (
    _VirtualizedScrollListBase,
    visible_row_range,
)
from ...data.collection_view import CollectionView
from ..base._thumb_drag_lock import begin_thumb_drag, captured_pointer_pos, end_thumb_drag
from ...theme.design_metrics import resolve_design_size

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import Theme
    from ...theme.font_manager import _FontInstance


_HEADER_HEIGHT = 28
_ROW_HEIGHT = 26
_SCROLLBAR_WIDTH = 12
_MIN_COL_WIDTH = 20
_RESIZE_HIT_ZONE = 5
_TEXT_CACHE_LIMIT = 256


@dataclass
class GridColumn:
    """Descriptor for a single column in :class:`DataGridControl`."""

    key: str
    title: str
    width: int = 120
    sortable: bool = True
    min_width: int = _MIN_COL_WIDTH


@dataclass
class GridRow:
    """A single data row for :class:`DataGridControl`."""

    data: dict[str, Any]
    row_id: Any = None


SelectRowCallback = Callable[[int, "GridRow"], None] | None
SortCallback = Callable[[str, bool], None] | None  # (column_key, ascending)


class DataGridControl(_VirtualizedScrollListBase):
    """Virtualized multi-column table control.

    Features
    --------
    - Scrollable rows with optional vertical scrollbar.
    - Header row with sort indicators; click a column header to sort.
    - Column resize by dragging the right edge of each header cell.
    - Single-row keyboard navigation (arrow keys, Page Up/Down, Home/End).
    - ``on_select`` callback when a row is activated by click or keyboard.
    - ``on_sort`` callback when the user changes the sort column/direction.
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        columns: list[GridColumn] | None = None,
        rows: list[GridRow] | None = None,
        *,
        row_height: int = _ROW_HEIGHT,
        show_scrollbar: bool = True,
        font_role: str = "medium",
        on_select: SelectRowCallback = None,
        on_sort: SortCallback = None,
    ) -> None:
        super().__init__(control_id, rect)
        self._columns: list[GridColumn] = list(columns) if columns else []
        self._rows: list[GridRow] = list(rows) if rows else []
        self._row_height: int = max(8, int(row_height))
        self._show_scrollbar: bool = bool(show_scrollbar)
        self._font_role: str = font_role
        self._on_select: SelectRowCallback = on_select
        self._on_sort: SortCallback = on_sort

        self._selected_row: int = -1

        self._sort_col: str | None = None
        self._sort_asc: bool = True

        # Column resize state
        self._resize_col: int | None = None  # index being resized
        self._resize_start_x: int = 0
        self._resize_start_w: int = 0

        # Hot-path caches
        self._col_offsets_cache: list[int] = [0]
        self._col_offsets_dirty: bool = True
        self._draw_font_role: str = "data_grid.cell"
        # Cache rendered text surfaces: (str_value, color_rgb) -> Surface.
        # Avoids re-rendering identical cell text on every frame.
        self._text_cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()

        self.tab_index = 0

    _FONT_SCALE: float = 1.125   # 18/16 — slightly larger for data grid cells

    # ------------------------------------------------------------------
    # Data API
    # ------------------------------------------------------------------

    def set_columns(self, columns: list[GridColumn]) -> None:
        self._columns = list(columns)
        self._col_offsets_dirty = True
        self.invalidate()

    def set_rows(self, rows: list[GridRow]) -> None:
        self._rows = list(rows)
        self._selected_row = -1
        self._scroll_offset = 0
        self.invalidate()

    def set_collection_view(self, cv: CollectionView | None) -> None:
        """Populate rows from a :class:`~gui_do.core.collection_view.CollectionView`.

        Each item in *cv* is converted to a :class:`GridRow` if it is not
        already one — plain dicts become ``GridRow(data=item)`` and other
        values are wrapped as ``GridRow(data={"value": item})``.
        Pass ``None`` to clear without replacing the source.
        """
        if cv is None:
            self.set_rows([])
            return
        old_rows = self._rows

        def _row_key(row: GridRow) -> tuple[str, Any]:
            if row.row_id is not None:
                return ("id", row.row_id)
            data = row.data
            try:
                hash(data)
                return ("h", data)
            except TypeError:
                return ("i", id(data))

        reusable: dict[tuple[str, Any], list[GridRow]] = {}
        for row in old_rows:
            reusable.setdefault(_row_key(row), []).append(row)

        selected_key = None
        if 0 <= self._selected_row < len(old_rows):
            selected_key = _row_key(old_rows[self._selected_row])

        converted: list[GridRow] = []
        for item in cv.iter_items():
            if isinstance(item, GridRow):
                converted.append(item)
                continue
            target_data = item if isinstance(item, dict) else {"value": item}

            # Same (tag, value) shape as _row_key; the value is a dict or an int,
            # so it is typed Any to match the reusable-map key type.
            key: tuple[str, Any]
            try:
                hash(target_data)
                key = ("h", target_data)
            except TypeError:
                key = ("i", id(target_data))
            bucket = reusable.get(key)
            if bucket:
                row = bucket.pop()
                row.data = target_data
                converted.append(row)
            else:
                converted.append(GridRow(data=target_data))

        self._rows = converted
        if selected_key is not None:
            self._selected_row = next(
                (i for i, row in enumerate(converted) if _row_key(row) == selected_key),
                -1,
            )
        else:
            self._selected_row = -1
        self._clamp_scroll()
        self.invalidate()

    def bind_collection_view(
        self,
        cv: CollectionView,
        on_refresh: Callable[[], None] | None = None,
    ) -> Callable[[], None]:
        """Subscribe to *cv* so this control auto-updates whenever *cv* refreshes.

        Immediately populates the control from *cv* and registers a subscriber.
        Returns an unsub callable; call it to detach the live subscription.
        An optional *on_refresh* callback is fired after each sync.
        """
        self.set_collection_view(cv)

        def _on_cv_refresh() -> None:
            self.set_collection_view(cv)
            if on_refresh is not None:
                on_refresh()

        return cv.subscribe(_on_cv_refresh)

    def append_row(self, row: GridRow) -> None:
        self._rows.append(row)
        self.invalidate()

    def remove_row(self, index: int) -> bool:
        if not (0 <= index < len(self._rows)):
            return False
        self._rows.pop(index)
        if self._selected_row >= len(self._rows):
            self._selected_row = len(self._rows) - 1
        self.invalidate()
        return True

    def clear_rows(self) -> None:
        self._rows.clear()
        self._selected_row = -1
        self._scroll_offset = 0
        self.invalidate()

    @property
    def row_count(self) -> int:
        return len(self._rows)

    @property
    def rows(self) -> list[GridRow]:
        return list(self._rows)

    @property
    def selected_row_index(self) -> int:
        return self._selected_row

    @property
    def selected_row(self) -> GridRow | None:
        if 0 <= self._selected_row < len(self._rows):
            return self._rows[self._selected_row]
        return None

    # ------------------------------------------------------------------
    # Sort state
    # ------------------------------------------------------------------

    @property
    def sort_column(self) -> str | None:
        return self._sort_col

    @property
    def sort_ascending(self) -> bool:
        return self._sort_asc

    # ------------------------------------------------------------------
    # Geometry helpers
    # ------------------------------------------------------------------

    def _header_height_for(self, theme: Theme | None = None) -> int:
        """Header height for the space at hand (design when no theme)."""
        if theme is None:
            return _HEADER_HEIGHT
        return max(1, resolve_design_size(theme, _HEADER_HEIGHT))

    def _row_area_top(self, theme: Theme | None = None) -> int:
        """Rows (and the scrollbar) start below the header, resolved for a draw."""
        return self._header_height_for(theme)

    def _header_rect(self, theme: Theme | None = None) -> Rect:
        return Rect(self.rect.x, self.rect.y, self.rect.width, self._header_height_for(theme))

    def _content_rect(self, theme: Theme | None = None) -> Rect:
        header_h = self._header_height_for(theme)
        bar_w = self._scrollbar_width_for(theme) if self._show_scrollbar else 0
        return Rect(
            self.rect.x,
            self.rect.y + header_h,
            max(1, self.rect.width - bar_w),
            max(1, self.rect.height - header_h),
        )

    def _content_height(self) -> int:
        return len(self._rows) * self._row_height

    def _col_x_offsets(self) -> list[int]:
        """Return list of x pixel offsets (from content_rect.x) for each column."""
        if self._col_offsets_dirty:
            offsets = [0]
            for col in self._columns:
                offsets.append(offsets[-1] + col.width)
            self._col_offsets_cache = offsets
            self._col_offsets_dirty = False
        return self._col_offsets_cache

    def _col_x_offsets_for(self, theme: Theme | None = None) -> list[int]:
        """Column x offsets in the caller's space (design with no theme).

        Mirrors the draw, which resolves every column width through the theme's
        factory — a hit path using the design offsets maps a physical pointer onto
        the wrong column boundary once the display scale departs from 1.0.
        """
        if theme is None:
            return self._col_x_offsets()
        offsets = [0]
        for col in self._columns:
            offsets.append(offsets[-1] + max(1, resolve_design_size(theme, col.width)))
        return offsets

    def _row_at_y(self, y: int, theme: Theme | None = None) -> int:
        """Row index at pixel y, relative to the content area's top (see the list view).

        The scroll offset is projected into the space the draw used, so a scrolled
        grid maps a physical pointer onto the painted row at every display scale.
        """
        row_h = self._row_height_for(theme)
        viewport = max(1, self.rect.height - self._header_height_for(theme))
        scroll = self._hit_scroll_offset(theme, len(self._rows), row_h, viewport)
        return (y + scroll) // max(1, row_h)

    def _get_cached_text_surface(
        self,
        font: _FontInstance,
        text: str,
        color: tuple,
    ) -> pygame.Surface:
        return self._cached_text(font, text, color)

    def _scroll_to_row(self, index: int, theme: Theme | None = None) -> None:
        if not self._rows:
            return
        index = max(0, min(index, len(self._rows) - 1))
        top = index * self._row_height
        bottom = top + self._row_height
        vh = self._viewport_height(theme)
        if top < self._scroll_offset:
            self._scroll_offset = top
        elif bottom > self._scroll_offset + vh:
            self._scroll_offset = bottom - vh
        self._clamp_scroll(theme)

    # ------------------------------------------------------------------
    # UiNode overrides
    # ------------------------------------------------------------------

    def accepts_focus(self) -> bool:
        return self.visible and self.enabled and self.tab_index >= 0

    def handle_event(
        self,
        event: GuiEvent,
        app: GuiApplication,
        theme: Theme | None = None,
    ) -> bool:
        if not self.visible or not self.enabled:
            if self._scrollbar_dragging:
                end_thumb_drag(app, self.control_id)
            self._scrollbar_dragging = False
            return False

        event_pointer = event.pos if isinstance(event.pos, tuple) and len(event.pos) == 2 else None
        pointer = event_pointer if event_pointer is not None else app.logical_pointer_pos

        if event.kind == EventType.MOUSE_MOTION and self._scrollbar_dragging:
            pointer_pos = captured_pointer_pos(app, self.control_id, "y", control=self)
            if isinstance(pointer_pos, tuple) and len(pointer_pos) == 2:
                handle_rect = self._scrollbar_handle_rect(theme)
                sb_rect = self._scrollbar_rect(theme)
                if handle_rect is not None and sb_rect is not None:
                    top = pointer_pos[1] - self._scrollbar_drag_anchor
                    top = min(max(top, sb_rect.y), sb_rect.bottom - handle_rect.height)
                    self._set_scroll_from_handle_top(top, theme)
                    return True

        if (
            event.kind == EventType.MOUSE_BUTTON_UP
            and event.button == 1
            and self._scrollbar_dragging
        ):
            self._scrollbar_dragging = False
            end_thumb_drag(app, self.control_id)
            return True

        if (
            event.kind == EventType.MOUSE_BUTTON_DOWN
            and event.button == 1
            and isinstance(pointer, tuple)
            and len(pointer) == 2
        ):
            handle_rect = self._scrollbar_handle_rect(theme)
            sb_rect = self._scrollbar_rect(theme)
            if (
                handle_rect is not None
                and sb_rect is not None
                and self._thumb_pressed(pointer, handle_rect)
            ):
                self._scrollbar_dragging = True
                self._scrollbar_drag_anchor = begin_thumb_drag(
                    app,
                    self.control_id,
                    "y",
                    sb_rect,
                    (int(pointer[0]), int(pointer[1])),
                    handle_rect,
                )
                return True

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1:
            return self._handle_mouse_down(event, theme)

        if event.kind == EventType.MOUSE_MOTION:
            return self._handle_mouse_motion(event, theme)

        if event.kind == EventType.MOUSE_BUTTON_UP and event.button == 1:
            if self._resize_col is not None:
                self._resize_col = None
                return True
            return False

        if event.kind == EventType.MOUSE_WHEEL:
            pointer = (
                event.pos
                if isinstance(event.pos, tuple) and len(event.pos) == 2
                else app.logical_pointer_pos
            )
            if not (
                isinstance(pointer, tuple)
                and len(pointer) == 2
                and self.rect.collidepoint(pointer)
            ):
                return False
            delta = event.wheel_delta
            self._scroll_offset -= int(delta) * self._row_height * 3
            self._clamp_scroll(theme)
            self.invalidate()
            return True

        if event.kind == EventType.KEY_DOWN and self._focused and event.key is not None:
            return self._handle_key(event.key, theme)

        return False

    def _handle_mouse_down(self, event: GuiEvent, theme: Theme | None = None) -> bool:
        pos = event.pos
        if pos is None:
            return False
        header = self._header_rect(theme)
        cr = self._content_rect(theme)

        # --- Check header area ---
        if header.collidepoint(pos):
            # Check for column resize hot zones first — the zone and the column
            # boundaries are resolved like the draw paints them.
            offsets = self._col_x_offsets_for(theme)
            resize_zone = (
                _RESIZE_HIT_ZONE
                if theme is None
                else max(1, resolve_design_size(theme, _RESIZE_HIT_ZONE))
            )
            for i, col in enumerate(self._columns):
                right_x = header.x + offsets[i + 1]
                if abs(pos[0] - right_x) <= resize_zone:
                    self._resize_col = i
                    self._resize_start_x = pos[0]
                    self._resize_start_w = col.width
                    return True
            # Otherwise, check sort click
            for i, col in enumerate(self._columns):
                col_x = header.x + offsets[i]
                col_rect = Rect(col_x, header.y, offsets[i + 1] - offsets[i], header.height)
                if col_rect.collidepoint(pos) and col.sortable:
                    if self._sort_col == col.key:
                        self._sort_asc = not self._sort_asc
                    else:
                        self._sort_col = col.key
                        self._sort_asc = True
                    if self._on_sort is not None:
                        try:
                            self._on_sort(self._sort_col, self._sort_asc)
                        except Exception:
                            pass
                    self.invalidate()
                    return True
            return True

        # --- Content area ---
        if cr.collidepoint(pos):
            rel_y = pos[1] - cr.y
            idx = self._row_at_y(rel_y, theme)
            if 0 <= idx < len(self._rows):
                self._selected_row = idx
                if self._on_select is not None:
                    try:
                        self._on_select(idx, self._rows[idx])
                    except Exception:
                        pass
                self.invalidate()
                return True
        return False

    def _handle_mouse_motion(self, event: GuiEvent, theme: Theme | None = None) -> bool:
        if self._resize_col is None:
            return False
        if event.pos is None:
            return False
        # The pointer delta arrives in the event's space (physical at scene level,
        # window space inside a zoomed window); column widths are design pixels, so
        # divide by the same ratio the draw resolves them at.
        ratio = 1.0 if theme is None else draw_ratio(theme)
        dx = int((event.pos[0] - self._resize_start_x) / ratio) if ratio else 0
        new_w = max(self._columns[self._resize_col].min_width, self._resize_start_w + dx)
        if self._columns[self._resize_col].width != new_w:
            self._columns[self._resize_col].width = new_w
            self._col_offsets_dirty = True
            self.invalidate()
        return True

    def _handle_key(self, key: int, theme: Theme | None = None) -> bool:
        if not self._rows:
            return False
        cur = self._selected_row
        new_idx: int | None = None
        if key == pygame.K_UP:
            new_idx = max(0, cur - 1) if cur > 0 else 0
        elif key == pygame.K_DOWN:
            new_idx = min(len(self._rows) - 1, cur + 1 if cur >= 0 else 0)
        elif key == pygame.K_HOME:
            new_idx = 0
        elif key == pygame.K_END:
            new_idx = len(self._rows) - 1
        elif key == pygame.K_PAGEUP:
            rows_per_page = max(1, self._viewport_height(theme) // self._row_height)
            new_idx = max(0, (max(cur, 0)) - rows_per_page)
        elif key == pygame.K_PAGEDOWN:
            rows_per_page = max(1, self._viewport_height(theme) // self._row_height)
            new_idx = min(len(self._rows) - 1, (max(cur, 0)) + rows_per_page)
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER) and 0 <= cur < len(self._rows):
            if self._on_select is not None:
                try:
                    self._on_select(cur, self._rows[cur])
                except Exception:
                    pass
            return True

        if new_idx is not None and new_idx != cur:
            self._selected_row = new_idx
            self._scroll_to_row(new_idx, theme)
            self.invalidate()
            return True
        return False

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        row_h = self._draw_row_height(theme)
        if not self.visible:
            return

        bg = getattr(theme, "background", (30, 30, 30))
        header_bg = getattr(theme, "panel", (50, 50, 60))
        text_col = theme.text
        sel_col = theme.highlight
        border_col = getattr(theme, "border", (80, 80, 90))
        focus_col = getattr(theme, "focus", (100, 160, 255))

        font = theme.fonts.font_instance(
            self._draw_font_role,
            size=theme.fonts.scaled_size(self._FONT_SCALE),
        )
        r = self.rect
        pygame.draw.rect(surface, bg, r)

        # PD-30: the chrome hairlines are design pixels — resolve the 1px
        # borders/separators, the 2px focus ring and the 2px handle corner
        # through the draw ratio so a 4K session paints 2x weight. Identity
        # keeps the raw values byte-exact (round(1*1.0)==1, round(2*1.0)==2).
        ratio = draw_ratio(theme)
        hairline = max(1, round(1 * ratio))
        thick = max(1, round(2 * ratio))

        # Everything the draw places is projected through the ratio: column widths,
        # header height and the scroll offset are design values, and using them raw
        # inside a canvas rect made columns a different size than at full size and
        # let the scroll run past the last row.
        header_h = max(1, resolve_design_size(theme, _HEADER_HEIGHT))
        header = Rect(r.x, r.y, r.width, header_h)
        cr = Rect(r.x, r.y + header_h, r.width, max(1, r.height - header_h))
        col_widths = [max(1, resolve_design_size(theme, col.width)) for col in self._columns]
        offsets = []
        _offset_x = 0
        for _col_w in col_widths:
            offsets.append(_offset_x)
            _offset_x += _col_w
        # self.rect is ALREADY the canvas rect inside a scaled draw: multiplying by the
        # ratio again collapsed the viewport to one row at small zooms.
        viewport_height = max(1, r.height - header_h)
        scroll_draw = self._scroll_draw_offset(theme, len(self._rows), row_h, viewport_height)

        # --- Header ---
        pygame.draw.rect(surface, header_bg, header)
        for i, col in enumerate(self._columns):
            col_w = col_widths[i]
            col_x = header.x + offsets[i]
            col_rect = Rect(col_x, header.y, col_w, header_h)
            # Border right
            pygame.draw.line(
                surface,
                border_col,
                (col_x + col_w - hairline, header.y),
                (col_x + col_w - hairline, header.bottom - 1),
                width=hairline,
            )
            title = col.title
            if col.sortable and self._sort_col == col.key:
                title += " ▲" if self._sort_asc else " ▼"
            ts = self._get_cached_text_surface(font, title, text_col)
            surface.blit(
                ts,
                (col_rect.x + 4, col_rect.y + (col_rect.height - ts.get_height()) // 2),
            )

        # Header bottom border
        pygame.draw.line(
            surface,
            border_col,
            (header.x, header.bottom - hairline),
            (header.right, header.bottom - hairline),
            width=hairline,
        )

        # --- Rows (clipped to content rect) ---
        old_clip = surface.get_clip()
        content_clip = cr.clip(old_clip) if old_clip else cr
        surface.set_clip(content_clip)

        row_height = row_h
        # Exact range: a "+ 2" margin drew rows wholly below the viewport, which read
        # as one extra (sliver) row at the bottom edge at small scale.
        first_row, last_row = visible_row_range(
            scroll_draw, row_height, viewport_height, len(self._rows)
        )

        for i in range(first_row, last_row):
            if i >= len(self._rows):
                break
            row = self._rows[i]
            row_y = cr.y + i * row_height - scroll_draw
            row_rect = Rect(cr.x, row_y, cr.width, row_height)

            if i == self._selected_row:
                pygame.draw.rect(surface, sel_col, row_rect)

            # Draw cells. Each cell is clipped to its own rect: at very small scales
            # the label is wider than its column, and an unclipped blit spilled the
            # neighbouring cells' text into each other.
            for j, col in enumerate(self._columns):
                col_w = col_widths[j]
                col_x = cr.x + offsets[j]
                cell = Rect(col_x, row_y, max(1, col_w), row_height)
                surface.set_clip(cell.clip(content_clip))
                val = row.data.get(col.key, "")
                val_str = str(val)
                ts = self._get_cached_text_surface(font, val_str, text_col)
                surface.blit(ts, (col_x + 4, row_y + (row_height - ts.get_height()) // 2))
                surface.set_clip(content_clip)
                # column separator
                pygame.draw.line(
                    surface,
                    border_col,
                    (col_x + col_w - hairline, row_y),
                    (col_x + col_w - hairline, row_y + row_height - 1),
                    width=hairline,
                )

            # row bottom border
            pygame.draw.line(
                surface,
                border_col,
                (cr.x, row_y + row_height - hairline),
                (cr.x + cr.width, row_y + row_height - hairline),
                width=hairline,
            )

        surface.set_clip(old_clip)

        # --- Scrollbar (computed inline using already-derived cr/content/viewport) ---
        # Paint the bar the same geometry the control hit-tests (one source), and
        # record it so a press lands where the thumb is drawn once the window is
        # scaled — the inline copy here built a different rect and recorded nothing.
        sb_rect = self._scrollbar_rect(theme)
        handle_rect = self._scrollbar_handle_rect(theme)
        if sb_rect is not None and handle_rect is not None:
            self._record_drawn_handle(handle_rect, theme)
            pygame.draw.rect(surface, theme.dark, sb_rect)
            pygame.draw.rect(surface, theme.medium, handle_rect, border_radius=thick)

        # --- Focus ring ---
        if self._focused:
            pygame.draw.rect(surface, focus_col, r, thick)
