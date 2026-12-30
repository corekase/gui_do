"""The Data-bound tab: virtualized lists, a tab strip and a canvas, wired live.

Each list gets a small in-memory data set so scrolling and selection are real. The
canvas draws in its own logical pixel space each frame, which is the case where a
scaled window must present a buffer at the *draw rect* rather than resizing it.
"""

from __future__ import annotations

import pygame
from pygame import Rect

from gui_do import (
    CanvasControl,
    DataGridControl,
    GridColumn,
    GridRow,
    LabelControl,
    ListItem,
    ListViewControl,
    TabControl,
    TabItem,
    TreeNode,
    TreeControl,
    UiNode,
)

from .controls_demo_page_base import ControlsDemoPage
from .controls_demo_specs import (
    CONTROLS_DEMO_PAGE_CAPTION_GAP,
    CONTROLS_DEMO_PAGE_CAPTION_HEIGHT,
    CONTROLS_DEMO_PAGE_PADDING,
)
from gui_do.app.virtual_resolution import resolve_virtual_metric

_CAPTION_H = 16
_CAPTION_GAP = 2
_ROW_GAP = 8
_COLUMN_GAP = 16
_STATUS_H = 20

_ROWS: tuple[tuple[str, str, int], ...] = (
    ("Data grid", "data_grid", 110),
    ("List view", "list_view", 100),
    ("Tree", "tree", 110),
    ("Tabs", "tabs", 34),
    ("Canvas", "canvas", 100),
)


def _grid_columns() -> list[GridColumn]:
    # Column widths are design pixels: the grid resolves them once at draw.
    # Pre-resolving here made the grid scale twice (4x columns at 4K).
    return [
        GridColumn(key="id", title="ID", width=48, sortable=False),
        GridColumn(key="name", title="Name", width=120),
        GridColumn(key="state", title="State", width=90),
    ]


def _grid_rows(count: int = 14) -> list[GridRow]:
    states = ("idle", "running", "done")
    return [
        GridRow(data={"id": index, "name": f"Item {index:02d}", "state": states[index % 3]})
        for index in range(1, count + 1)
    ]


class DataBoundPage(ControlsDemoPage):
    """Data-bound controls, wired into a status line."""

    key = "data_bound"
    placeholder_note = None

    def __init__(self, rect: Rect, *, caption: str, host: object | None = None) -> None:
        self._slots: dict[str, tuple[LabelControl, UiNode]] = {}
        self.status = LabelControl(
            "controls_demo_data_status", Rect(0, 0, 1, 1), "Data status: –", align="left"
        )
        self._frame = 0
        # Design-px slot metrics resolve through the host's virtual resolution.
        self._slot_caption_h = resolve_virtual_metric(host, _CAPTION_H)
        self._slot_caption_gap = resolve_virtual_metric(host, _CAPTION_GAP)
        self._row_gap = resolve_virtual_metric(host, _ROW_GAP)
        self._column_gap = resolve_virtual_metric(host, _COLUMN_GAP)
        self._status_h = resolve_virtual_metric(host, _STATUS_H)
        self._rows = tuple(
            (cap, attr, resolve_virtual_metric(host, height)) for cap, attr, height in _ROWS
        )
        # Canvas draws in physical pixels (its logical buffer follows the rect),
        # so the animated dot's metrics resolve too.
        self._dot_radius = resolve_virtual_metric(host, 12)
        self._dot_step_px = resolve_virtual_metric(host, 3)
        super().__init__(rect, caption=caption, host=host)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _init_content(self, rect: Rect) -> None:
        self.panel.add_at(self.status, self._pad, self._pad)
        self._create_controls()
        self.layout(rect)

    def _create_controls(self) -> None:
        self.data_grid = DataGridControl(
            "demo_data_grid", Rect(0, 0, 1, 110), _grid_columns(), _grid_rows(),
            row_height=22,
            on_select=lambda index, row: self._set_status(f"grid row {index}"),
        )
        self.list_view = ListViewControl(
            "demo_list_view", Rect(0, 0, 1, 100),
            [ListItem(label=f"Entry {index:02d}") for index in range(1, 21)],
            row_height=24,
            on_select=lambda index, item: self._set_status(f"list item {index}"),
        )
        self.tree = TreeControl(
            "demo_tree", Rect(0, 0, 1, 110),
            [
                TreeNode("Project", children=[
                    TreeNode("Source", children=[TreeNode("main.py"), TreeNode("utils.py")]),
                    TreeNode("Assets", children=[TreeNode("icon.png")]),
                ]),
                TreeNode("Build"),
            ],
            row_height=20,
            on_select=lambda node, *_a: self._set_status(f"tree {node.label}"),
        )
        self.tabs = TabControl(
            "demo_data_tabs", Rect(0, 0, 1, 34),
            items=[TabItem("overview", "Overview"), TabItem("details", "Details"),
                   TabItem("history", "History")],
            on_change=lambda key: self._set_status(f"tab {key}"),
        )
        self.canvas = CanvasControl("demo_data_canvas", Rect(0, 0, 1, 100), max_events=32)

        for caption, attr, _height in self._rows:
            control = getattr(self, attr)
            title = LabelControl(
                f"demo_data_caption_{attr}", Rect(0, 0, 1, self._slot_caption_h), caption, align="left"
            )
            self._slots[attr] = (title, control)
            self.panel.add_at(control, 0, 0)
            self.panel.add_at(title, 0, 0)

    # ------------------------------------------------------------------
    # Live wiring
    # ------------------------------------------------------------------

    def _set_status(self, text: str) -> None:
        self.status.text = f"Data status: {text}"

    def update(self, dt_seconds: float) -> None:
        """Draw into the canvas in its own logical pixels (it presents scaled)."""
        self._frame += 1
        surface = self.canvas.canvas
        surface.fill((18, 24, 32))
        step = (self._frame * self._dot_step_px) % max(1, surface.get_width())
        pygame.draw.circle(surface, (90, 200, 220), (step, surface.get_height() // 2), self._dot_radius)
        self.canvas.invalidate()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def layout(self, rect: Rect) -> None:
        super().layout(rect)
        page = Rect(rect)
        pad = self._pad
        inner_w = max(1, int(page.width) - pad * 2)
        top = page.top + pad + self._page_caption_h + self._page_caption_gap
        self.status.set_rect(Rect(page.left + pad, top, inner_w, self._status_h))
        body_top = top + self._status_h + self._page_caption_gap
        body_bottom = page.bottom - pad
        body_h = max(1, body_bottom - body_top)

        row_heights = [self._slot_caption_h + self._slot_caption_gap + height + self._row_gap
                       for _c, _a, height in self._rows]
        total = sum(row_heights)
        columns = max(2, -(-total // body_h))
        columns = min(columns, len(self._rows))
        col_w = max(1, (inner_w - self._column_gap * (columns - 1)) // columns)

        x = page.left + pad
        y = body_top
        column = 0
        for (_caption, attr, height), row_h in zip(self._rows, row_heights):
            if y + row_h - self._row_gap > body_bottom and column + 1 < columns:
                column += 1
                x = page.left + pad + column * (col_w + self._column_gap)
                y = body_top
            title, control = self._slots[attr]
            title.set_rect(Rect(x, y, col_w, self._slot_caption_h))
            control_rect = Rect(x, y + self._slot_caption_h + self._slot_caption_gap, col_w, height)
            control.set_rect(control_rect)
            if isinstance(control, CanvasControl):
                # A canvas owns a logical buffer size: it follows a real resize, and
                # the render zoom must not touch it (the control presents it scaled).
                control.set_logical_size(int(control_rect.width), int(control_rect.height))
            y += row_h

    # ------------------------------------------------------------------
    # Introspection (used by probes)
    # ------------------------------------------------------------------

    def controls(self) -> tuple[UiNode, ...]:
        return tuple(self._slots[attr][1] for _caption, attr, _height in self._rows)

    def captions(self) -> tuple[LabelControl, ...]:
        return tuple(self._slots[attr][0] for _caption, attr, _height in self._rows)

    def control_by_id(self, control_id: str) -> object:
        for control in self.controls():
            if getattr(control, "control_id", None) == control_id:
                return control
        return None


__all__ = ["DataBoundPage"]
