"""The Composite tab: container and composite controls hosted and wired live.

Same shape as the other pages: labelled slots in design pixels, two columns wide, a
status line every control reports into, and one *nested* case — a ScrollView holding
a tall label — because a drag control inside a container inside a zoomed window is
where the coordinate-space bugs live.
"""

from __future__ import annotations

import pygame
from pygame import Rect

from gui_do import (
    DockPane,
    DockTabs,
    DockWorkspace,
    DockWorkspacePanel,
    ErrorBoundary,
    ExpanderControl,
    LabelControl,
    LayoutAxis,
    OverlayPanelControl,
    PanelControl,
    ScrollViewControl,
    SplitterControl,
    UiNode,
)

from .controls_demo_page_base import ControlsDemoPage
from .controls_demo_specs import (
    CONTROLS_DEMO_PAGE_CAPTION_GAP,
    CONTROLS_DEMO_PAGE_CAPTION_HEIGHT,
    CONTROLS_DEMO_PAGE_PADDING,
)

_CAPTION_H = 16
_CAPTION_GAP = 2
_ROW_GAP = 8
_COLUMN_GAP = 16
_STATUS_H = 20

_ROWS: tuple[tuple[str, str, int], ...] = (
    ("Panel", "panel_inner", 44),
    ("Scroll view", "scroll_view", 90),
    ("Splitter", "splitter", 70),
    ("Expander", "expander", 80),
    ("Overlay panel", "overlay", 44),
    ("Error boundary", "boundary", 44),
    ("Dock workspace", "dock_workspace", 60),
)

_LINE_COUNT = 24
_LINE_PITCH = 18          # design px per content row
_LABEL_FONT_SIZE = 12     # fits inside _LINE_PITCH, so rows never overlap


class CompositePage(ControlsDemoPage):
    """Composite-tier controls, nested one level deep, wired into a status line."""

    key = "composite"
    placeholder_note = None

    def __init__(self, rect: Rect, *, caption: str) -> None:
        self._slots: dict[str, tuple[LabelControl, UiNode]] = {}
        self.status = LabelControl(
            "controls_demo_composite_status", Rect(0, 0, 1, 1), "Composite status: –", align="left"
        )
        super().__init__(rect, caption=caption)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _init_content(self, rect: Rect) -> None:
        self.panel.add_at(self.status, CONTROLS_DEMO_PAGE_PADDING, CONTROLS_DEMO_PAGE_PADDING)
        self._create_controls()
        self.layout(rect)

    def _create_controls(self) -> None:
        self.panel_inner = PanelControl("demo_composite_panel", Rect(0, 0, 1, 44))
        self.panel_inner.add_at(
            LabelControl("demo_composite_panel_label", Rect(0, 0, 1, 18), "Inside a panel", align="left"), 8, 8
        )

        # One label per row, each exactly one row pitch tall: a single tall label
        # centres its text inside its rect and leaves matching blank bands above
        # and below, which reads as empty rows in the scroll view.
        self.scroll_view = ScrollViewControl(
            "demo_composite_scroll_view", Rect(0, 0, 1, 90), scroll_y=True
        )
        self.scroll_rows: list[LabelControl] = []
        for index in range(1, _LINE_COUNT + 1):
            row = LabelControl(
                f"demo_composite_scroll_row_{index:02d}",
                Rect(0, 0, 400, _LINE_PITCH),
                f"Row {index:02d} of scrollable content",
                align="left",
            )
            row.font_size = _LABEL_FONT_SIZE
            self.scroll_view.add(row, 0, (index - 1) * _LINE_PITCH)
            self.scroll_rows.append(row)

        self.splitter = SplitterControl(
            "demo_composite_splitter", Rect(0, 0, 1, 70),
            axis=LayoutAxis.VERTICAL, ratio=0.5,
            on_ratio_changed=lambda ratio, *_a: self._set_status(f"splitter {ratio:.2f}"),
        )

        self.expander = ExpanderControl(
            "demo_composite_expander", Rect(0, 0, 1, 80), title="Details", body_height=48,
            on_toggled=lambda expanded: self._set_status(f"expander {'open' if expanded else 'closed'}"),
        )
        self.expander_label = LabelControl(
            "demo_composite_expander_label", Rect(0, 0, 1, 18), "Expander body", align="left"
        )
        self.expander.add_child(self.expander_label)

        self.overlay = OverlayPanelControl("demo_composite_overlay", Rect(0, 0, 1, 44))
        self.overlay.add_at(
            LabelControl("demo_composite_overlay_label", Rect(0, 0, 1, 18), "Overlay content", align="left"), 6, 6
        )

        self.boundary_child = PanelControl("demo_composite_boundary_child", Rect(0, 0, 1, 44))
        self.boundary_child.add_at(
            LabelControl("demo_composite_boundary_label", Rect(0, 0, 1, 18), "Guarded content", align="left"), 6, 6
        )
        self.boundary = ErrorBoundary(self.boundary_child, error_text="Guarded panel failed")

        # A dock workspace with two panes: the last composite control without a home,
        # and the only one whose text lives in a generated tab strip.
        self.dock_workspace = DockWorkspacePanel(
            "demo_composite_dock_workspace",
            Rect(0, 0, 1, 60),
            DockWorkspace(
                DockTabs(
                    "demo_dock_tabs",
                    [DockPane("outline", "Outline"), DockPane("console", "Console")],
                )
            ),
            on_change=lambda pane_id: self._set_status(f"dock pane {pane_id}"),
        )

        for caption, attr, _height in _ROWS:
            control = getattr(self, attr)
            title = LabelControl(
                f"demo_composite_caption_{attr}", Rect(0, 0, 1, _CAPTION_H), caption, align="left"
            )
            self._slots[attr] = (title, control)
            self.panel.add_at(control, 0, 0)
            self.panel.add_at(title, 0, 0)

    # ------------------------------------------------------------------
    # Live wiring
    # ------------------------------------------------------------------

    def _set_status(self, text: str) -> None:
        self.status.text = f"Composite status: {text}"

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def layout(self, rect: Rect) -> None:
        super().layout(rect)
        page = Rect(rect)
        pad = CONTROLS_DEMO_PAGE_PADDING
        inner_w = max(1, int(page.width) - pad * 2)
        top = page.top + pad + CONTROLS_DEMO_PAGE_CAPTION_HEIGHT + CONTROLS_DEMO_PAGE_CAPTION_GAP
        self.status.set_rect(Rect(page.left + pad, top, inner_w, _STATUS_H))
        body_top = top + _STATUS_H + CONTROLS_DEMO_PAGE_CAPTION_GAP
        body_bottom = page.bottom - pad
        body_h = max(1, body_bottom - body_top)

        row_heights = [_CAPTION_H + _CAPTION_GAP + height + _ROW_GAP for _c, _a, height in _ROWS]
        total = sum(row_heights)
        columns = max(2, -(-total // body_h))
        columns = min(columns, len(_ROWS))
        col_w = max(1, (inner_w - _COLUMN_GAP * (columns - 1)) // columns)

        x = page.left + pad
        y = body_top
        column = 0
        for (_caption, attr, height), row_h in zip(_ROWS, row_heights):
            if y + row_h - _ROW_GAP > body_bottom and column + 1 < columns:
                column += 1
                x = page.left + pad + column * (col_w + _COLUMN_GAP)
                y = body_top
            title, control = self._slots[attr]
            title.set_rect(Rect(x, y, col_w, _CAPTION_H))
            control.set_rect(Rect(x, y + _CAPTION_H + _CAPTION_GAP, col_w, height))
            y += row_h

        # Nested children follow their container (design space).
        self.panel_inner.children[0].set_rect(
            Rect(self.panel_inner.rect.left + 8, self.panel_inner.rect.top + 8,
                 max(1, self.panel_inner.rect.width - 16), 18)
        )
        # The expander lays out its own body children (ExpanderControl.layout_children).
        self.expander.layout_children()
        for container in (self.overlay, self.boundary_child):
            for child in container.children:
                child.set_rect(
                    Rect(container.rect.left + 6, container.rect.top + 6,
                         max(1, container.rect.width - 12), 18)
                )

        # Rows span the visible content width (viewport minus the scrollbar), so no
        # blank band sits between the text and the bar at any zoom.
        view = self.scroll_view
        row_w = max(1, view.viewport_rect().width)
        for index, row in enumerate(self.scroll_rows):
            view.set_child_content_rect(row, Rect(0, index * _LINE_PITCH, row_w, _LINE_PITCH))

    # ------------------------------------------------------------------
    # Introspection (used by probes)
    # ------------------------------------------------------------------

    def controls(self) -> tuple[UiNode, ...]:
        return tuple(self._slots[attr][1] for _caption, attr, _height in _ROWS)

    def captions(self) -> tuple[LabelControl, ...]:
        return tuple(self._slots[attr][0] for _caption, attr, _height in _ROWS)

    def control_by_id(self, control_id: str):
        for control in self.controls():
            if getattr(control, "control_id", None) == control_id:
                return control
        return None


__all__ = ["CompositePage"]
