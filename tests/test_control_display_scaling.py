"""Display-scale (virtual resolution) hit alignment for list-family controls.

Regression (user's 4K report, control channel): rows paint at the display
scale while the hit paths divided physical pointers by design row heights and
added the raw design scroll offset, so clicks landed on the wrong rows; the
data grid's header/resize hit rects stayed at design size while the draw
resolved them; the notification panel shared the raw-offset defect and never
received the theme at its click sites.

Space rules encoded here (mirroring the draw paths):
- scene-level controls: rect/pointer are physical; row pitch, scroll
  projection and hit rects resolve through the theme's graphics factory.
- identity (1080p) sessions must behave exactly as before.
"""

from __future__ import annotations

import unittest

from pygame import Rect

from gui_do.controls.chrome.notification_panel_control import NotificationPanelControl
from gui_do.controls.data.data_grid_control import DataGridControl, GridColumn, GridRow
from gui_do.controls.data.list_view_control import ListItem, ListViewControl
from gui_do.controls.data.tree_control import TreeControl, TreeNode
from gui_do.controls.input.text_input_control import TextInputControl
from gui_do.events.gui_event import EventType
from gui_do.overlays.notification_center import NotificationCenter, NotificationRecord
from tests import scaling_probe as probe


def scaled_theme(scale: float = 2.0):
    """A theme whose graphics factory resolves design pixels at *scale* —
    what the application theme carries on a 4K display with a 1080p reference."""
    return probe.scaled_theme(scale)


def click(control, point, app=None, theme=None) -> bool:
    return bool(
        control.handle_event(
            probe.event(EventType.MOUSE_BUTTON_DOWN, point),
            app or probe.StubApp(),
            theme,
        )
    )


class TestTreeRowHitsAtDisplayScale(unittest.TestCase):
    def _tree(self, rows: int = 10) -> TreeControl:
        return TreeControl("tree", Rect(0, 0, 600, 800), [TreeNode(f"node{i}") for i in range(rows)])

    def test_click_hits_the_painted_row(self):
        theme = scaled_theme()
        tree = self._tree()
        for row in (0, 3, 7):
            # drawn pitch 52 (design 26 x 2): row centre = row * 52 + 26
            click(tree, (300, row * 52 + 26), theme=theme)
            self.assertEqual(tree._selected_row_index, row, f"row {row}")

    def test_scrolled_click_hits_the_painted_row(self):
        theme = scaled_theme()
        tree = self._tree(rows=30)
        tree._scroll_offset = 200
        # scroll_draw = 200 * 2 = 400; row 8 top = 8*52 - 400 = 16, centre 42
        click(tree, (300, 42), theme=theme)
        self.assertEqual(tree._selected_row_index, 8)


class TestListViewRowHitsAtDisplayScale(unittest.TestCase):
    def _list(self, items: int = 20) -> ListViewControl:
        return ListViewControl("lv", Rect(0, 0, 400, 600), [ListItem(f"item{i}") for i in range(items)])

    def test_click_hits_the_painted_row(self):
        theme = scaled_theme()
        view = self._list()
        for row in (0, 5, 10):
            # drawn pitch 56 (design 28 x 2): row centre = row * 56 + 28
            click(view, (200, row * 56 + 28), theme=theme)
            self.assertIn(row, view._selected_set, f"row {row}")

    def test_scrolled_click_hits_the_painted_row(self):
        theme = scaled_theme()
        view = self._list(items=40)
        view._scroll_offset = 100
        # scroll_draw = 100 * 2 = 200; row 4 top = 4*56 - 200 = 24, centre 52
        click(view, (200, 52), theme=theme)
        self.assertIn(4, view._selected_set)


class TestDataGridHitsAtDisplayScale(unittest.TestCase):
    def _grid(self, rows: int = 30) -> DataGridControl:
        cols = [
            GridColumn("a", "A", width=120),
            GridColumn("b", "B", width=150),
            GridColumn("c", "C", width=130),
        ]
        data = [GridRow({"a": i, "b": i * 2, "c": i * 3}) for i in range(rows)]
        return DataGridControl("grid", Rect(0, 0, 600, 800), cols, data)

    def test_scrolled_row_click_hits_the_painted_row(self):
        theme = scaled_theme()
        grid = self._grid()
        grid._scroll_offset = 200
        # header 56, pitch 52, scroll_draw 400: row 8 top = 56 + 416 - 400 = 72
        click(grid, (300, 98), theme=theme)
        self.assertEqual(grid._selected_row, 8)

    def test_sort_click_lands_inside_the_resolved_header(self):
        theme = scaled_theme()
        grid = self._grid()
        # bottom half of the 56px header, inside column a (resolved width 240)
        click(grid, (100, 40), theme=theme)
        self.assertEqual(grid._sort_col, "a")

    def test_resize_hot_zone_follows_resolved_columns(self):
        theme = scaled_theme()
        grid = self._grid()
        # resolved boundary between columns a|b at x=240, zone 10 physical
        click(grid, (245, 30), theme=theme)
        self.assertEqual(grid._resize_col, 0)


class TestNotificationRowHitsAtDisplayScale(unittest.TestCase):
    def test_scrolled_click_marks_the_painted_row(self):
        theme = scaled_theme()
        center = NotificationCenter()
        for i in range(20):
            center.add(NotificationRecord(message=f"note {i}"))
        panel = NotificationPanelControl("np", Rect(0, 0, 500, 600), center)
        panel._scroll_offset = 200
        # metrics x2: row 120, header 64; scroll_draw = 200 * 2 = 400;
        # row 4 top = 64 + 480 - 400 = 144, centre 204
        click(panel, (200, 204), theme=theme)
        self.assertTrue(center.all_records[4].read)


class TestIdentityHitsUnchanged(unittest.TestCase):
    """At display scale 1.0 every control must behave exactly as before."""

    def test_tree_click_at_identity(self):
        theme = probe.theme()
        tree = TreeControl("tree", Rect(0, 0, 600, 800), [TreeNode(f"n{i}") for i in range(10)])
        click(tree, (300, 3 * 26 + 13), theme=theme)
        self.assertEqual(tree._selected_row_index, 3)

    def test_list_view_click_at_identity(self):
        theme = probe.theme()
        view = ListViewControl("lv", Rect(0, 0, 400, 600), [ListItem(f"i{i}") for i in range(20)])
        click(view, (200, 5 * 28 + 14), theme=theme)
        self.assertIn(5, view._selected_set)

    def test_grid_sort_click_at_identity(self):
        theme = probe.theme()
        cols = [GridColumn("a", "A", width=120)]
        grid = DataGridControl("grid", Rect(0, 0, 600, 800), cols, [GridRow({"a": 0})])
        click(grid, (100, 14), theme=theme)
        self.assertEqual(grid._sort_col, "a")

    def test_grid_resize_zone_at_identity(self):
        theme = probe.theme()
        cols = [GridColumn("a", "A", width=120), GridColumn("b", "B", width=150)]
        grid = DataGridControl("grid", Rect(0, 0, 600, 800), cols, [GridRow({"a": 0, "b": 1})])
        click(grid, (124, 14), theme=theme)
        self.assertEqual(grid._resize_col, 0)


if __name__ == "__main__":
    unittest.main()
