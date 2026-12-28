"""TreeControl — virtualized hierarchical tree view with expand/collapse."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from collections.abc import Callable

import pygame
from pygame import Rect

from ...events.gui_event import EventType, GuiEvent
from ..base._virtualized_scroll_list_base import _VirtualizedScrollListBase
from ..base._hit_space import draw_ratio
from ...data.collection_view import CollectionView
from ..base._thumb_drag_lock import begin_thumb_drag, captured_pointer_pos, end_thumb_drag
from ...theme.design_metrics import resolve_design_size

if TYPE_CHECKING:
    from ...app.gui_application import GuiApplication
    from ...theme.color_theme import ColorTheme
    from ...theme.font_manager import _FontInstance


SelectCallback = Callable[["TreeNode", int], None] | None
ExpandCallback = Callable[["TreeNode", bool], None] | None

_INDENT_WIDTH = 18
_ROW_HEIGHT = 26
_ARROW_SIZE = 8
_SCROLLBAR_WIDTH = 12
_TEXT_CACHE_LIMIT = 256


@dataclass
class TreeNode:
    """One node in a tree hierarchy.

    *children* contains child nodes (empty list for leaves).
    *expanded* controls whether children are visible.
    *data* is an optional application payload attached to the node.
    """

    label: str
    children: list[TreeNode] = field(default_factory=list)
    expanded: bool = False
    enabled: bool = True
    data: Any = None
    icon: str | None = None  # reserved for future icon rendering

    @property
    def is_leaf(self) -> bool:
        return len(self.children) == 0


class _FlatRow:
    """Internal flattened representation used for virtualised rendering."""

    __slots__ = ("depth", "index", "node")

    def __init__(self, node: TreeNode, depth: int, index: int) -> None:
        self.node = node
        self.depth = depth
        self.index = index


def _flatten(nodes: list[TreeNode], depth: int = 0) -> list[_FlatRow]:
    rows: list[_FlatRow] = []
    for node in nodes:
        rows.append(_FlatRow(node, depth, len(rows)))
        if node.expanded and node.children:
            rows.extend(_flatten(node.children, depth + 1))
    return rows


class TreeControl(_VirtualizedScrollListBase):
    """Hierarchical tree view control with virtualised rendering.

    Usage::

        root_nodes = [
            TreeNode("Folder A", children=[
                TreeNode("File 1"),
                TreeNode("File 2"),
            ], expanded=True),
            TreeNode("Folder B", children=[
                TreeNode("File 3"),
            ]),
        ]
        tree = TreeControl("tree", Rect(10, 10, 300, 400), root_nodes)
        tree.on_select = lambda node, row: print("selected", node.label)
        app.add(tree)
    """

    def __init__(
        self,
        control_id: str,
        rect: Rect,
        nodes: list[TreeNode] | None = None,
        *,
        row_height: int = _ROW_HEIGHT,
        indent_width: int = _INDENT_WIDTH,
        on_select: SelectCallback = None,
        on_expand: ExpandCallback = None,
        show_scrollbar: bool = True,
        font_role: str = "body",
    ) -> None:
        super().__init__(control_id, rect)
        self._nodes: list[TreeNode] = list(nodes) if nodes else []
        self._row_height: int = max(8, int(row_height))
        self._indent_width: int = max(4, int(indent_width))
        self._on_select: SelectCallback = on_select
        self._on_expand: ExpandCallback = on_expand
        self._show_scrollbar: bool = bool(show_scrollbar)
        self._font_role: str = font_role
        self._selected_node: TreeNode | None = None
        self._selected_row_index: int = -1
        self._rows: list[_FlatRow] = []
        self._draw_font_role: str = "tree.row"
        self._text_cache: OrderedDict[tuple, pygame.Surface] = OrderedDict()
        self._rebuild_rows()
        self.tab_index = 0

    _FONT_SCALE: float = 1.0625   # 17/16 — slightly larger for tree row legibility

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def nodes(self) -> list[TreeNode]:
        return list(self._nodes)

    @property
    def selected_node(self) -> TreeNode | None:
        return self._selected_node

    @property
    def scroll_offset(self) -> int:
        return self._scroll_offset

    # ------------------------------------------------------------------
    # Mutation API
    # ------------------------------------------------------------------

    def set_nodes(self, nodes: list[TreeNode]) -> None:
        """Replace the root node list."""
        self._nodes = list(nodes)
        self._selected_node = None
        self._selected_row_index = -1
        self._scroll_offset = 0
        self._rebuild_rows()
        self.invalidate()

    def set_collection_view(self, cv: CollectionView | None) -> None:
        """Populate root nodes from a :class:`~gui_do.core.collection_view.CollectionView`.

        Converts each item in *cv* to a :class:`TreeNode` if it is not already
        one.  The conversion rules are:

        * :class:`TreeNode` items are passed through unchanged.
        * Any other value uses ``str(item)`` as the label, with no children.

        Pass ``None`` to clear the tree.
        """
        if cv is None:
            self.set_nodes([])
            return
        converted: list[TreeNode] = []
        for item in cv.iter_items():
            if isinstance(item, TreeNode):
                converted.append(item)
            else:
                converted.append(TreeNode(label=str(item)))
        self.set_nodes(converted)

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

    def expand(self, node: TreeNode) -> None:
        """Expand *node* and rebuild the flat row cache."""
        if not node.is_leaf:
            node.expanded = True
            self._rebuild_rows()
            self.invalidate()
            if self._on_expand:
                try:
                    self._on_expand(node, True)
                except Exception:
                    pass

    def collapse(self, node: TreeNode) -> None:
        """Collapse *node* and rebuild the flat row cache."""
        node.expanded = False
        self._rebuild_rows()
        self.invalidate()
        if self._on_expand:
            try:
                self._on_expand(node, False)
            except Exception:
                pass

    def toggle(self, node: TreeNode) -> None:
        """Toggle expand/collapse for *node*."""
        if node.expanded:
            self.collapse(node)
        else:
            self.expand(node)

    def select(self, node: TreeNode | None) -> None:
        """Programmatically select a node (None clears selection)."""
        self._selected_node = node
        self._selected_row_index = self._row_index_for_node(node)
        self.invalidate()

    def expand_all(self) -> None:
        """Recursively expand all nodes."""
        self._set_all_expanded(self._nodes, True)
        self._rebuild_rows()
        self.invalidate()

    def collapse_all(self) -> None:
        """Recursively collapse all nodes."""
        self._set_all_expanded(self._nodes, False)
        self._rebuild_rows()
        self.invalidate()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _set_all_expanded(self, nodes: list[TreeNode], value: bool) -> None:
        for node in nodes:
            node.expanded = value
            self._set_all_expanded(node.children, value)

    def _rebuild_rows(self) -> None:
        self._rows = _flatten(self._nodes)
        # Reassign indices to match position in flat list
        for i, row in enumerate(self._rows):
            row.index = i

        self._selected_row_index = self._row_index_for_node(self._selected_node)

    def _row_index_for_node(self, node: TreeNode | None) -> int:
        if node is None:
            return -1
        for i, row in enumerate(self._rows):
            if row.node is node:
                return i
        return -1

    def _content_height(self) -> int:
        return len(self._rows) * self._row_height

    def _total_height(self) -> int:
        return self._content_height()

    def _visible_rect(self, theme: ColorTheme | None = None) -> Rect:
        """Content area (excluding the bar), resolved for the caller's space.

        During a scaled draw ``self.rect`` is the canvas rect, so the bar width must be
        the one being drawn — otherwise rows stop short of the bar on the right.
        """
        return Rect(self.rect.x, self.rect.y, self._row_draw_width(theme), self.rect.height)

    def _row_at(self, pos: tuple, theme: ColorTheme | None = None) -> int:
        """Return the flat row index at pixel position, or -1."""
        vr = self._visible_rect(theme)
        if not vr.collidepoint(pos):
            return -1
        row_h = self._draw_row_height(theme)
        scroll = self._hit_scroll_offset(theme, len(self._rows), row_h, vr.height)
        rel_y = pos[1] - vr.y + scroll
        idx = rel_y // max(1, row_h)
        if 0 <= idx < len(self._rows):
            return idx
        return -1

    def _indent_for(self, theme: ColorTheme | None = None) -> int:
        """Indent per depth level in the caller's space (design when no theme)."""
        if theme is None:
            return max(4, int(self._indent_width))
        return max(2, resolve_design_size(theme, max(4, int(self._indent_width))))

    def _arrow_size_for(self, theme: ColorTheme | None = None) -> int:
        """Disclosure-triangle size in the caller's space (design when no theme)."""
        if theme is None:
            return int(_ARROW_SIZE)
        return max(3, resolve_design_size(theme, _ARROW_SIZE))

    def _arrow_rect(self, row_rect: Rect, depth: int, theme: ColorTheme | None = None) -> Rect:
        """Return the rect of the expand/collapse arrow for a row.

        A draw hands the scaled theme in, so the triangle and the indent follow the
        ratio instead of staying at their design size inside a scaled row.
        """
        indent = self._indent_for(theme)
        size = self._arrow_size_for(theme)
        ax = row_rect.x + depth * indent
        ay = row_rect.y + (row_rect.height - size) // 2
        return Rect(ax, ay, size, size)

    def _get_cached_text_surface(self, font: _FontInstance, cache_key: tuple, label: str, color: tuple[int, int, int]) -> pygame.Surface:
        return self._cached_text(font, label, color)

    def handle_event(self, event: GuiEvent, app: GuiApplication, theme: ColorTheme | None = None) -> bool:
        if not self.visible or not self.enabled:
            if self._scrollbar_dragging:
                end_thumb_drag(app, self.control_id)
            self._scrollbar_dragging = False
            return False

        vr = self._visible_rect(theme)
        event_pointer = event.pos if isinstance(event.pos, tuple) and len(event.pos) == 2 else None
        pointer = event_pointer if event_pointer is not None else app.logical_pointer_pos

        if event.kind == EventType.MOUSE_MOTION and self._scrollbar_dragging:
            pointer_pos = captured_pointer_pos(app, self.control_id, "y", control=self)
            if isinstance(pointer_pos, tuple) and len(pointer_pos) == 2:
                handle_rect = self._scrollbar_handle_rect(theme)
                sb_rect = self._scrollbar_rect(theme)
                if handle_rect is not None and sb_rect is not None:
                    handle_top = pointer_pos[1] - self._scrollbar_drag_anchor
                    handle_top = min(max(handle_top, sb_rect.y), sb_rect.bottom - handle_rect.height)
                    self._set_scroll_from_handle_top(handle_top, theme)
                    self.invalidate()
                    return True

        if event.kind == EventType.MOUSE_BUTTON_UP and event.button == 1 and self._scrollbar_dragging:
            self._scrollbar_dragging = False
            end_thumb_drag(app, self.control_id)
            return True

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1 and isinstance(pointer, tuple) and len(pointer) == 2:
            handle_rect = self._scrollbar_handle_rect(theme)
            sb_rect = self._scrollbar_rect(theme)
            if handle_rect is not None and sb_rect is not None and self._thumb_pressed(pointer, handle_rect):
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

        # Mouse wheel scrolling
        if event.kind == EventType.MOUSE_WHEEL and isinstance(pointer, tuple) and self.rect.collidepoint(pointer):
            self._scroll_offset -= int(event.wheel_delta) * self._row_height
            self._clamp_scroll(theme)
            self.invalidate()
            return True

        if event.kind == EventType.MOUSE_BUTTON_DOWN and event.button == 1:
            if not (isinstance(pointer, tuple) and len(pointer) == 2):
                return False
            row_idx = self._row_at(pointer, theme)
            if row_idx < 0:
                return vr.collidepoint(pointer)
            row = self._rows[row_idx]
            node = row.node
            if not node.enabled:
                return True
            # Check if click is on the arrow — the row rect the draw painted, so the
            # arrow hit agrees with the painted triangle at every display scale.
            row_h = self._draw_row_height(theme)
            scroll = self._hit_scroll_offset(theme, len(self._rows), row_h, vr.height)
            row_y = vr.y + row_idx * row_h - scroll
            rr = Rect(vr.x, row_y, vr.width, row_h)
            ar = self._arrow_rect(rr, row.depth, theme)
            if not node.is_leaf and isinstance(pointer, tuple) and ar.collidepoint(pointer):
                self.toggle(node)
            else:
                # Single-click on node label selects and also toggles expand
                if not node.is_leaf:
                    self.toggle(node)
                old = self._selected_node
                self._selected_node = node
                self._selected_row_index = row_idx
                if node is not old:
                    self.invalidate()
                    if self._on_select:
                        try:
                            self._on_select(node, row_idx)
                        except Exception:
                            pass
            return True

        if event.kind == EventType.KEY_DOWN and self._selected_node is not None:
            key = event.key
            sel_idx = self._selected_row_index
            if key == pygame.K_DOWN and sel_idx < len(self._rows) - 1:
                new_row = self._rows[sel_idx + 1]
                self._selected_node = new_row.node
                self._selected_row_index = sel_idx + 1
                self._scroll_to_row(sel_idx + 1, theme)
                self.invalidate()
                if self._on_select:
                    try:
                        self._on_select(new_row.node, sel_idx + 1)
                    except Exception:
                        pass
                return True
            if key == pygame.K_UP and sel_idx > 0:
                new_row = self._rows[sel_idx - 1]
                self._selected_node = new_row.node
                self._selected_row_index = sel_idx - 1
                self._scroll_to_row(sel_idx - 1, theme)
                self.invalidate()
                if self._on_select:
                    try:
                        self._on_select(new_row.node, sel_idx - 1)
                    except Exception:
                        pass
                return True
            if key == pygame.K_RIGHT and sel_idx >= 0:
                node = self._rows[sel_idx].node
                if not node.is_leaf and not node.expanded:
                    self.expand(node)
                return True
            if key == pygame.K_LEFT and sel_idx >= 0:
                node = self._rows[sel_idx].node
                if not node.is_leaf and node.expanded:
                    self.collapse(node)
                return True

        return False

    def _scroll_to_row(self, row_idx: int, theme: ColorTheme | None = None) -> None:
        row_y = row_idx * self._row_height
        vh = self._viewport_height(theme)
        if row_y < self._scroll_offset:
            self._scroll_offset = row_y
        elif row_y + self._row_height > self._scroll_offset + vh:
            self._scroll_offset = row_y + self._row_height - vh
        self._clamp_scroll(theme)

    def draw(self, surface: pygame.Surface, theme: ColorTheme) -> None:
        row_h = self._draw_row_height(theme)
        if not self.visible:
            return

        bg = theme.background
        text_col = theme.text
        disabled_col = (text_col[0] >> 1, text_col[1] >> 1, text_col[2] >> 1)
        sel_col = theme.highlight
        arrow_col = theme.medium

        font_size = theme.fonts.scaled_size(self._FONT_SCALE)
        font = theme.fonts.font_instance(self._draw_font_role, size=font_size)

        vr = self._visible_rect(theme)
        pygame.draw.rect(surface, bg, self.rect)

        # Clip rendering to visible area
        old_clip = surface.get_clip()
        surface.set_clip(vr.clip(old_clip) if old_clip else vr)

        try:
            scroll_draw = self._scroll_draw_offset(theme, len(self._rows), row_h, vr.height)
            for i, row in enumerate(self._rows):
                row_y = vr.y + i * row_h - scroll_draw
                if row_y + row_h < vr.y:
                    continue
                if row_y > vr.bottom:
                    break
                rr = Rect(vr.x, row_y, vr.width, row_h)
                node = row.node
                depth = row.depth
                # Row background
                if i == self._selected_row_index:
                    pygame.draw.rect(surface, sel_col, rr)
                # Arrow for non-leaf nodes
                if not node.is_leaf:
                    ar = self._arrow_rect(rr, depth, theme)
                    if node.expanded:
                        # Draw down-pointing arrow
                        pygame.draw.polygon(surface, arrow_col, [
                            (ar.left, ar.top),
                            (ar.right, ar.top),
                            (ar.centerx, ar.bottom),
                        ])
                    else:
                        # Draw right-pointing arrow
                        pygame.draw.polygon(surface, arrow_col, [
                            (ar.left, ar.top),
                            (ar.right, ar.centery),
                            (ar.left, ar.bottom),
                        ])
                # Label
                indent = self._indent_for(theme)
                text_x = vr.x + (depth + 1) * indent + 2
                col = disabled_col if not node.enabled else text_col
                if font:
                    cache_key = (self._draw_font_role, font_size, node.label, col)
                    txt = self._get_cached_text_surface(font, cache_key, node.label, col)
                    surface.blit(txt, (text_x, row_y + (row_h - txt.get_height()) // 2))
        finally:
            surface.set_clip(old_clip)

        # Scrollbar
        # Paint the bar in the draw's own space: the design rect inside a canvas
        # rect is taller than the control, so the visible bar was clipped and its
        # thumb ended short of the visible bottom.
        sb_rect = self._scrollbar_rect(theme)
        handle_rect = self._scrollbar_handle_rect(theme)
        self._record_drawn_handle(handle_rect, theme)
        if sb_rect is not None and handle_rect is not None:
            pygame.draw.rect(surface, theme.dark, sb_rect)
            pygame.draw.rect(surface, theme.medium, handle_rect, border_radius=max(1, round(2 * draw_ratio(theme))))
