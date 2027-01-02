"""ListViewControl — virtualized scrollable list with selection."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast
from collections.abc import Callable

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ..base._virtualized_scroll_list_base import _VirtualizedScrollListBase, visible_row_range
from ..base._hit_space import draw_ratio
from ...data.collection_view import CollectionView
from ..base._thumb_drag_lock import begin_thumb_drag, captured_pointer_pos, end_thumb_drag

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ..composite.scroll_view_control import ScrollViewControl
    from ...theme.color_theme import ColorTheme, Theme
    from ...theme.font_manager import _FontInstance


@dataclass
class ListItem:
    label: str
    value: Any = field(default=None)
    enabled: bool = True
    data: Any = None

    def __post_init__(self) -> None:
        if self.value is None:
            self.value = self.label


SelectCallback = Callable[[int, "ListItem"], None] | None

_SCROLLBAR_WIDTH = 12
_TEXT_CACHE_LIMIT = 256


class ListViewControl(_VirtualizedScrollListBase):
    """Virtualized list control with single or multi-select."""

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        items: list[ListItem] | None = None,
        *,
        row_height: int = 28,
        selected_index: int = -1,
        on_select: SelectCallback = None,
        multi_select: bool = False,
        show_scrollbar: bool = True,
        font_role: str = "medium",
    ) -> None:
        super().__init__(control_id, rect)
        self._items: list[ListItem] = list(items) if items else []
        self._row_height: int = max(8, int(row_height))
        self._on_select: SelectCallback = on_select
        self._multi_select: bool = bool(multi_select)
        self._show_scrollbar: bool = bool(show_scrollbar)
        self._font_role: str = font_role
        self._selected_indices: list[int] = []
        self._selected_set: set = set()
        self._hovered_index: int = -1
        self.tab_index = 0
        self._draw_font_role: str = "list_view.row"
        self._text_cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()

        if 0 <= selected_index < len(self._items):
            self._selected_indices = [selected_index]
        self._ensure_selection_invariant()

    _FONT_SCALE: float = 1.125   # 18/16 — slightly larger for list view rows

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def items(self) -> list[ListItem]:
        return list(self._items)

    @property
    def selected_index(self) -> int:
        return self._selected_indices[0] if self._selected_indices else -1

    @selected_index.setter
    def selected_index(self, value: int) -> None:
        if 0 <= value < len(self._items):
            self._selected_indices = [value]
        else:
            self._selected_indices = []
        self._ensure_selection_invariant()
        self.invalidate()

    @property
    def selected_indices(self) -> list[int]:
        return list(self._selected_indices)

    @property
    def selected_item(self) -> ListItem | None:
        idx = self.selected_index
        if 0 <= idx < len(self._items):
            return self._items[idx]
        return None

    @property
    def scroll_offset(self) -> int:
        return self._scroll_offset

    # ------------------------------------------------------------------
    # Mutation API
    # ------------------------------------------------------------------

    def set_items(self, items: list[ListItem]) -> None:
        self._items = list(items)
        self._selected_indices = []
        self._ensure_selection_invariant()
        self._scroll_offset = 0
        self.invalidate()

    def set_collection_view(self, cv: CollectionView | None) -> None:
        """Populate the list from a :class:`~gui_do.core.collection_view.CollectionView`.

        Converts each item in *cv* to a :class:`ListItem` if it is not already
        one (using ``str(item)`` for the label and the raw item as the value).
        Pass ``None`` to clear without replacing the source.
        """
        if cv is None:
            self.set_items([])
            return
        old_items = self._items

        def _value_key(value: Any) -> tuple[str, Any]:
            try:
                hash(value)
                return ("h", value)
            except TypeError:
                return ("i", id(value))

        reusable: dict[tuple[str, Any], list[ListItem]] = {}
        for existing in old_items:
            key = _value_key(existing.value)
            reusable.setdefault(key, []).append(existing)

        selected_keys = {
            _value_key(old_items[idx].value)
            for idx in self._selected_indices
            if 0 <= idx < len(old_items)
        }

        converted: list[ListItem] = []
        for item in cv.iter_items():
            if isinstance(item, ListItem):
                converted.append(item)
                continue
            key = _value_key(item)
            bucket = reusable.get(key)
            if bucket:
                cell = bucket.pop()
                cell.label = str(item)
                cell.value = item
                converted.append(cell)
            else:
                converted.append(ListItem(label=str(item), value=item))

        self._items = converted
        if selected_keys:
            selected = [
                i
                for i, item in enumerate(converted)
                if _value_key(item.value) in selected_keys
            ]
            if not self._multi_select and selected:
                selected = [selected[0]]
            self._selected_indices = selected
            self._selected_set = set(selected)
        self._clamp_scroll()
        self._ensure_selection_invariant()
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

    def append_item(self, item: ListItem) -> None:
        self._items.append(item)
        self._ensure_selection_invariant()
        self.invalidate()

    def remove_item(self, index: int) -> bool:
        if not (0 <= index < len(self._items)):
            return False
        self._items.pop(index)
        self._selected_indices = [
            (i - 1 if i > index else i) for i in self._selected_indices if i != index
        ]
        self._ensure_selection_invariant()
        self.invalidate()
        return True

    def item_count(self) -> int:
        return len(self._items)

    def select(self, index: int, *, scroll_to: bool = True, theme: Theme | None = None) -> None:
        if not (0 <= index < len(self._items)):
            return
        if not self._multi_select:
            self._selected_indices = [index]
            self._selected_set = {index}
        elif index not in self._selected_indices:
            self._selected_indices.append(index)
            self._selected_set.add(index)
        if scroll_to:
            self.scroll_to_item(index, theme)
        if self._on_select is not None:
            try:
                self._on_select(index, self._items[index])
            except Exception:
                pass
        self.invalidate()

    def _ensure_selection_invariant(self) -> None:
        """Keep at least one item selected whenever the list has items."""
        if not self._items:
            self._selected_indices = []
            self._selected_set = set()
            return
        valid = [i for i in self._selected_indices if 0 <= i < len(self._items)]
        if valid:
            self._selected_indices = valid
            self._selected_set = set(valid)
            return
        self._selected_indices = [0]
        self._selected_set = {0}

    def scroll_to_item(self, index: int, theme: Theme | None = None) -> None:
        if not self._items:
            return
        index = max(0, min(index, len(self._items) - 1))
        if self._try_scroll_parent_to_item(index):
            self.invalidate()
            return
        item_top = index * self._row_height
        item_bottom = item_top + self._row_height
        vh = self._viewport_height(theme)
        if item_top < self._scroll_offset:
            self._scroll_offset = item_top
        elif item_bottom > self._scroll_offset + vh:
            self._scroll_offset = item_bottom - vh
        self._clamp_scroll(theme)
        self.invalidate()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _viewport_height(self, theme: Theme | None = None) -> int:
        """Viewport height, clamped to an enclosing scroll view when present."""
        base_height = super()._viewport_height(theme)
        parent_scroll = self._parent_scroll_view()
        if parent_scroll is not None:
            parent_vh = getattr(parent_scroll, "_viewport_h", None)
            if callable(parent_vh):
                return max(1, min(base_height, int(parent_vh())))
        return base_height

    def _parent_scroll_view(self) -> ScrollViewControl | None:
        parent = self.parent
        if parent is None:
            return None
        required = ("set_scroll", "scroll_y", "_viewport_h", "children", "_child_content_rects")
        if all(hasattr(parent, name) for name in required):
            return cast("ScrollViewControl", parent)
        return None

    def _try_scroll_parent_to_item(self, index: int) -> bool:
        parent_scroll = self._parent_scroll_view()
        if parent_scroll is None or self._show_scrollbar:
            return False
        try:
            child_idx = parent_scroll.children.index(self)
            content_rect = parent_scroll._child_content_rects[child_idx]
            parent_view_h = int(parent_scroll._viewport_h())
            parent_scroll_y = int(parent_scroll.scroll_y)
        except Exception:
            return False

        item_top = int(content_rect.y) + (int(index) * self._row_height)
        item_bottom = item_top + self._row_height
        viewport_bottom = parent_scroll_y + parent_view_h

        if item_top < parent_scroll_y:
            parent_scroll.set_scroll(y=item_top)
            return True
        if item_bottom > viewport_bottom:
            parent_scroll.set_scroll(y=item_bottom - parent_view_h)
            return True
        return True

    def _content_height(self) -> int:
        return len(self._items) * self._row_height

    def preferred_size(
        self,
        available_width: int = -1,
        available_height: int = -1,
    ) -> tuple[int, int]:  # type: ignore[override]
        """Return preferred size as (available_width, content_height clamped to available).

        Useful for auto-sizing list views inside scroll containers or dialogs.
        """
        w = available_width if available_width > 0 else self.rect.width
        content_h = self._content_height()
        if available_height > 0:
            content_h = min(content_h, available_height)
        return (w, max(self._row_height, content_h))

    def capture_state(self) -> dict:  # type: ignore[override]
        """Return current selection indices and scroll offset."""
        return {
            "selected_indices": list(self._selected_indices),
            "scroll_offset": int(self._scroll_offset),
        }

    def restore_state(self, state: dict) -> None:  # type: ignore[override]
        """Restore selection and scroll offset from a captured state dict."""
        if "selected_indices" in state:
            indices = [int(i) for i in state["selected_indices"] if 0 <= int(i) < len(self._items)]
            self._selected_indices = indices
            self._selected_set = set(indices)
        if "scroll_offset" in state:
            self._scroll_offset = int(state["scroll_offset"])
            self._clamp_scroll()
        self.invalidate()

    def _content_rect(self, theme: ColorTheme | None = None) -> Rect:
        width = self.rect.width
        if self._scrollbar_track_rect(theme) is not None:
            width -= self._scrollbar_width_for(theme)
        return Rect(self.rect.x, self.rect.y, max(1, width), self.rect.height)

    def _row_at_y(self, y: int, theme: Theme | None = None) -> int:
        """Item index at pixel y (relative to the control's top).

        The rows are drawn at the ratio the theme carries, so hit-testing must divide
        by the same row height the draw used — otherwise an overlay-hosted list (whose
        events are in the painted space) maps every click to the first row. The scroll
        offset is projected into the same space the draw used, so a scrolled list maps
        a physical pointer onto the painted row at every display scale.
        """
        row_h = self._row_height_for(theme)
        scroll = self._hit_scroll_offset(theme, len(self._items), row_h, self._viewport_height())
        return (y + scroll) // max(1, row_h)

    def _get_cached_text_surface(
        self,
        font: _FontInstance,
        cache_key: tuple,
        label: str,
        color: tuple[int, int, int],
    ) -> pygame.Surface:
        return self._cached_text(font, label, color)

    def accepts_focus(self) -> bool:
        return self.visible and self.enabled and self.tab_index >= 0

    def reconcile_hover(self, wants_hover: bool) -> None:
        """Clear hover state when hovering ends."""
        if not wants_hover and self._hovered_index >= 0:
            self._hovered_index = -1
            self.invalidate()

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
            self._hovered_index = -1
            self.invalidate()
            return False

        event_pointer = event.pos if isinstance(event.pos, tuple) and len(event.pos) == 2 else None
        pointer = event_pointer if event_pointer is not None else app.logical_pointer_pos

        # Update hover state based on current pointer position (do this on every event)
        # But only clear hover if pointer is definitively outside the rect
        if isinstance(pointer, tuple) and len(pointer) == 2:
            if self.rect.collidepoint(pointer):
                content_rect = self._content_rect()
                if content_rect is not None and content_rect.collidepoint(pointer):
                    rel_y = pointer[1] - self.rect.y
                    idx = self._row_at_y(rel_y, theme)
                    # Bounds-check the index: only valid if it's within the items list
                    if not (0 <= idx < len(self._items)):
                        idx = -1
                    if idx != self._hovered_index:
                        self._hovered_index = idx
                        self.invalidate()
                else:
                    # Pointer is in rect but not in content (e.g., over scrollbar)
                    if self._hovered_index >= 0:
                        self._hovered_index = -1
                        self.invalidate()
            else:
                # Pointer is definitely outside the rect
                if self._hovered_index >= 0:
                    self._hovered_index = -1
                    self.invalidate()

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
            pos = event.pos
            if pos is None:
                return False
            if not self.rect.collidepoint(pos):
                return False
            sb_rect = self._scrollbar_rect(theme)
            if sb_rect is not None and sb_rect.collidepoint(pos):
                return True
            content_rect = self._content_rect()
            if not content_rect.collidepoint(pos):
                return False
            rel_y = pos[1] - self.rect.y
            idx = self._row_at_y(rel_y, theme)
            if 0 <= idx < len(self._items) and self._items[idx].enabled:
                self._toggle_or_select(idx)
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
            if self._parent_scroll_view() is not None and not self._show_scrollbar:
                # Embedded lists can delegate wheel scrolling to parent scrollviews.
                return False
            if self._max_scroll(theme) <= 0:
                return False
            delta = event.wheel_y
            self._scroll_offset -= int(delta) * self._row_height
            self._clamp_scroll(theme)
            self.invalidate()
            return True

        if event.kind == EventType.KEY_DOWN and self._focused and event.key is not None:
            return self._handle_key(event.key, event.mod, theme)

        return False

    def _toggle_or_select(self, idx: int) -> None:
        if self._multi_select and idx in self._selected_set:
            # Preserve at least one selected item when list has content.
            if len(self._selected_indices) > 1:
                self._selected_indices.remove(idx)
                self._selected_set.discard(idx)
        else:
            if not self._multi_select:
                self._selected_indices = [idx]
                self._selected_set = {idx}
            elif idx not in self._selected_set:
                self._selected_indices.append(idx)
                self._selected_set.add(idx)
        self._ensure_selection_invariant()
        if self._on_select is not None:
            try:
                self._on_select(idx, self._items[idx])
            except Exception:
                pass
        self.invalidate()

    def _handle_key(self, key: int, mod: int, theme: Theme | None = None) -> bool:
        if not self._items:
            return False
        current = self.selected_index
        new_idx: int | None = None
        if key == pygame.K_UP:
            new_idx = max(0, current - 1) if current > 0 else 0
        elif key == pygame.K_DOWN:
            new_idx = min(len(self._items) - 1, current + 1 if current >= 0 else 0)
        elif key == pygame.K_HOME:
            new_idx = 0
        elif key == pygame.K_END:
            new_idx = len(self._items) - 1
        elif key == pygame.K_PAGEUP:
            rows = max(1, self._viewport_height(theme) // self._row_height)
            new_idx = max(0, (max(current, 0)) - rows)
        elif key == pygame.K_PAGEDOWN:
            rows = max(1, self._viewport_height(theme) // self._row_height)
            new_idx = min(len(self._items) - 1, (max(current, 0)) + rows)
        elif key == pygame.K_SPACE and self._multi_select and current >= 0:
            self._toggle_or_select(current)
            return True
        if new_idx is not None and new_idx != current:
            self.select(new_idx, scroll_to=True, theme=theme)
            return True
        return False

    def draw(self, surface: pygame.Surface, theme: Theme) -> None:
        row_h = self._draw_row_height(theme)
        if not self.visible:
            return
        if theme is None or not hasattr(theme, "fonts") or theme.fonts is None:
            raise RuntimeError(
                "ListViewControl requires a non-None theme with a valid 'fonts' attribute. Ensure "
                "theme is passed everywhere this control is used."
            )

        r = self.rect
        # Background
        bg_color = theme.background
        pygame.draw.rect(surface, bg_color, r)

        font_size = theme.fonts.scaled_size(self._FONT_SCALE)
        font = theme.fonts.font_instance(self._draw_font_role, size=font_size)
        vh = self._viewport_height()
        # ``scroll_draw`` is consumed by the row loop below in every branch: with a parent
        # ScrollView the parent moves the clip and the rows keep their natural offsets.
        scroll_draw = 0
        if self._parent_scroll_view() is not None and not self._show_scrollbar:
            # Parent ScrollView movement determines visibility; render full list
            # so clip-based culling can show the correct rows at all offsets.
            first_row = 0
            last_row = len(self._items)
        else:
            # The scroll offset is a design value; the rows are drawn at the ratio, so
            # the index and the placement must use the projected offset or the list
            # scrolls past its last item and paints blank rows.
            scroll_draw = self._scroll_draw_offset(theme, len(self._items), row_h, vh)
            first_row, last_row = visible_row_range(scroll_draw, row_h, vh, len(self._items))

        content_rect = Rect(r.x, r.y, self._row_draw_width(theme), r.height)

        clip = surface.get_clip()
        # Keep the *effective* clip: inside a parent scroll view the incoming clip is the
        # viewport, and a per-row clip that restores to ``content_rect`` instead would
        # discard it and let rows paint below the viewport.
        content_clip = content_rect.clip(clip) if clip else content_rect
        surface.set_clip(content_clip)

        for i in range(first_row, last_row):
            if i >= len(self._items):
                break
            item = self._items[i]
            row_y = r.y + i * row_h - scroll_draw
            row_rect = Rect(content_rect.x, row_y, content_rect.width, row_h)

            # Draw hover highlight if this row is hovered (only one row at a time)
            if i == self._hovered_index or i in self._selected_set:
                pygame.draw.rect(surface, theme.highlight, row_rect)

            text_color = theme.text
            if not item.enabled:
                text_color = (text_color[0] >> 1, text_color[1] >> 1, text_color[2] >> 1)
            cache_key = (self._draw_font_role, font_size, item.label, text_color)
            text_surf = self._get_cached_text_surface(font, cache_key, item.label, text_color)
            # Keep a row's label inside its own band: at very small scales the text is
            # taller than the row and would otherwise bleed into its neighbours.
            surface.set_clip(row_rect.clip(content_clip))
            surface.blit(
                text_surf,
                (row_rect.x + 4, row_rect.y + (row_h - text_surf.get_height()) // 2),
            )
            surface.set_clip(content_clip)

        surface.set_clip(clip)

        # Paint the bar in the draw's own space: the design rect inside a canvas
        # rect is taller than the control, so the visible bar was clipped and its
        # thumb ended short of the visible bottom.
        sb_rect = self._scrollbar_rect(theme)
        handle_rect = self._scrollbar_handle_rect(theme)
        self._record_drawn_handle(handle_rect, theme)
        if sb_rect is not None and handle_rect is not None:
            pygame.draw.rect(surface, theme.dark, sb_rect)
            pygame.draw.rect(
                surface,
                theme.medium,
                handle_rect,
                border_radius=max(1, round(2 * draw_ratio(theme))),
            )
