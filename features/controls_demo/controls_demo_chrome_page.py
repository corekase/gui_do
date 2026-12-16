"""The Chrome tab: window-chrome controls hosted inside the demo window.

Chrome-tier controls are the risky tab: several are written against a *scene* root
rather than a window. Each one is hosted here and its behaviour recorded, so the
disposition (embedded / degraded / not embeddable) is evidence, not a guess — see
``plans/controls-demo-scaling/07-subplan-05-chrome-tab.md``.

The MenuStrip is built with both dynamic menus off (no ``app``/scene access) and the
PropertyInspector is handed a stand-in model, because the demo has no inspected
object to expose; both are noted as degraded in the stage log.
"""

from __future__ import annotations

from dataclasses import dataclass

from pygame import Rect

from gui_do import (
    ContextMenuItem,
    LabelControl,
    MenuEntry,
    MenuStripControl,
    NotificationCenter,
    NotificationPanelControl,
    NotificationRecord,
    PropertyInspectorPanel,
    StatusBarControl,
    StatusSlot,
    TaskPanelControl,
    ToastSeverity,
    ToolbarControl,
    ToolbarItem,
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
    ("Toolbar", "toolbar", 30),
    ("Status bar", "status_bar", 24),
    ("Notification panel", "notification_panel", 110),
    ("Property inspector", "inspector", 150),
    ("Menu strip", "menu_strip", 28),
    ("Task panel", "task_panel", 60),
)


@dataclass(frozen=True)
class _StandInDescriptor:
    """The bits of a property descriptor the inspector panel reads."""

    name: str
    label: str
    group: str = "Demo"


@dataclass(frozen=True)
class _StandInProperty:
    descriptor: _StandInDescriptor
    value: object


class _StandInModel:
    """Minimal inspector model (the demo has no registered target object)."""

    def __init__(self) -> None:
        self._rows = [
            _StandInProperty(_StandInDescriptor("name", "Name"), "Controls Demo"),
            _StandInProperty(_StandInDescriptor("size", "Size"), "1536 × 864"),
            _StandInProperty(_StandInDescriptor("theme", "Theme"), "built-in"),
        ]

    def grouped(self) -> dict[str, list[_StandInProperty]]:
        return {"Demo": list(self._rows)}

    def get_value(self, name: str) -> object:
        for row in self._rows:
            if row.descriptor.name == str(name):
                return row.value
        return None


class ChromePage(ControlsDemoPage):
    """Chrome-tier controls, hosted and wired into a status line."""

    key = "chrome"
    placeholder_note = None

    def __init__(self, rect: Rect, *, caption: str) -> None:
        self._slots: dict[str, tuple[LabelControl, UiNode]] = {}
        self.status = LabelControl(
            "controls_demo_chrome_status", Rect(0, 0, 1, 1), "Chrome status: –", align="left"
        )
        self._ticks = 0
        super().__init__(rect, caption=caption)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def _init_content(self, rect: Rect) -> None:
        self.panel.add_at(self.status, CONTROLS_DEMO_PAGE_PADDING, CONTROLS_DEMO_PAGE_PADDING)
        self._create_controls()
        self.layout(rect)

    def _create_controls(self) -> None:
        self.toolbar = ToolbarControl(
            "demo_chrome_toolbar", Rect(0, 0, 1, 30),
            items=[
                ToolbarItem("New", on_click=lambda: self._set_status("toolbar New")),
                ToolbarItem("Open", on_click=lambda: self._set_status("toolbar Open")),
                ToolbarItem(separator=True),
                ToolbarItem("Run", on_click=lambda: self._set_status("toolbar Run")),
            ],
        )
        self.status_bar = StatusBarControl(
            "demo_chrome_status_bar", Rect(0, 0, 1, 24),
            slots=[
                StatusSlot("state", text="Ready"),
                StatusSlot("mode", text="Design", align="center"),
                StatusSlot("clock", text="00:00", align="right", separator_after=False),
            ],
        )
        center = NotificationCenter(max_records=8)
        center.add(NotificationRecord(message="Build succeeded", title="Pipeline", severity=ToastSeverity.SUCCESS))
        center.add(NotificationRecord(message="Unsaved changes", title="Editor", severity=ToastSeverity.WARNING))
        self.notification_center = center
        self.notification_panel = NotificationPanelControl(
            "demo_chrome_notification_panel", Rect(0, 0, 1, 110), center
        )
        self.inspector = PropertyInspectorPanel(
            "demo_chrome_inspector", Rect(0, 0, 1, 150), _StandInModel(),
            on_select=lambda prop: self._set_status(f"inspector {prop.descriptor.label}"),
        )
        self.menu_strip = MenuStripControl(
            "demo_chrome_menu_strip",
            [
                MenuEntry("File", items=[ContextMenuItem("New"), ContextMenuItem("Quit")]),
                MenuEntry("Edit", items=[ContextMenuItem("Undo"), ContextMenuItem("Redo")]),
            ],
        )
        self.task_panel = TaskPanelControl(
            "demo_chrome_task_panel", Rect(0, 0, 1, 60), auto_hide=False
        )
        task_label = LabelControl(
            "demo_chrome_task_panel_label", Rect(0, 0, 1, 20), "Task panel content", align="left"
        )
        self.task_panel.add_at(task_label, 8, 6)

        for caption, attr, _height in _ROWS:
            control = getattr(self, attr)
            title = LabelControl(
                f"demo_chrome_caption_{attr}", Rect(0, 0, 1, _CAPTION_H), caption, align="left"
            )
            self._slots[attr] = (title, control)
            self.panel.add_at(control, 0, 0)
            self.panel.add_at(title, 0, 0)

    # ------------------------------------------------------------------
    # Live wiring
    # ------------------------------------------------------------------

    def _set_status(self, text: str) -> None:
        self.status.text = f"Chrome status: {text}"

    def update(self, dt_seconds: float) -> None:
        """Keep one status-bar slot live so a probe can prove the page ticks."""
        self._ticks += 1
        self.status_bar.set_slot_text("clock", f"t={self._ticks:03d}")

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


__all__ = ["ChromePage"]
