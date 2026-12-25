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
from types import SimpleNamespace

import pygame
from pygame import Rect

from features.controls_demo.controls_demo_composite_page import CompositePage
from gui_do.app.virtual_resolution import VirtualResolution
from gui_do.controls.chrome.menu_bar_control import MenuEntry, MenuStripControl
from gui_do.controls.chrome.notification_panel_control import NotificationPanelControl
from gui_do.controls.chrome.property_inspector_panel import PropertyInspectorPanel, _InspectorRow
from gui_do.controls.chrome.status_bar_control import StatusBarControl, StatusSlot
from gui_do.controls.composite.dock_workspace_panel import DockWorkspacePanel
from gui_do.controls.composite.scroll_view_control import ScrollViewControl
from gui_do.controls.data.data_grid_control import DataGridControl, GridColumn, GridRow
from gui_do.controls.data.list_view_control import ListItem, ListViewControl
from gui_do.controls.data.tab_control import TabControl, TabItem
from gui_do.controls.data.tree_control import TreeControl, TreeNode
from gui_do.controls.display.rich_label_control import RichLabelControl
from gui_do.controls.input.chip_input_control import ChipInputControl
from gui_do.controls.input.slider_control import LayoutAxis, SliderControl
from gui_do.controls.input.text_area_control import TextAreaControl
from gui_do.controls.input.text_input_control import TextInputControl
from gui_do.events.gui_event import EventType
from gui_do.layout.dock_workspace import DockPane, DockTabs, DockWorkspace
from gui_do.overlays.context_menu_manager import ContextMenuItem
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


class TestListScrollbarAtDisplayScale(unittest.TestCase):
    """The scrollbar event path resolves its geometry through the theme.

    Regression (4K report): the press/drag/wheel branches called the themeless
    geometry helpers. At scene level with display scale the themeless helpers
    treat the physical rect as design (design content "fits" the physical
    viewport), so the track vanished, the wheel clamped to zero and presses
    missed the painted thumb — while the same list scrolled fine at 1080p.
    """

    def _list(self, items: int = 20) -> ListViewControl:
        # design content 20 * 28 = 560; design viewport 600 / 2 = 300 at scale 2
        return ListViewControl("lv", Rect(0, 0, 400, 600), [ListItem(f"item{i}") for i in range(items)])

    def test_wheel_scrolls_at_display_scale(self):
        theme = scaled_theme()
        view = self._list()
        app = probe.StubApp()
        view.handle_event(probe.event(EventType.MOUSE_WHEEL, (200, 300), wheel_y=-3.0), app, theme)
        # 3 notches * 28 design row height; design travel is 560 - 300 = 260
        self.assertEqual(view._scroll_offset, 84)

    def test_scrollbar_press_starts_drag_on_the_painted_thumb(self):
        theme = scaled_theme()
        view = self._list()
        app = probe.StubApp()
        surface = pygame.Surface((400, 600))
        view.draw(surface, theme)
        handle = view._scrollbar_handle_rect(theme)
        self.assertIsNotNone(handle)
        click(view, (handle.x + handle.width // 2, handle.y + handle.height // 2), app=app, theme=theme)
        self.assertTrue(view._scrollbar_dragging)

    def test_thumb_drag_moves_scroll_offset(self):
        theme = scaled_theme()
        view = self._list()
        app = probe.StubApp()
        handle = view._scrollbar_handle_rect(theme)
        hx = handle.x + handle.width // 2
        hy = handle.y + handle.height // 2
        click(view, (hx, hy), app=app, theme=theme)
        app.set_logical_pointer_position((hx, hy + 60))
        view.handle_event(probe.event(EventType.MOUSE_MOTION, (hx, hy + 60)), app, theme)
        # physical travel 600 - 320 (thumb 160 design * 2) = 280; the 60 px drag
        # covers 60/280 of the 260 design-pixel travel
        self.assertEqual(view._scroll_offset, 56)


class TestSliderHandleFallbackAtDisplayScale(unittest.TestCase):
    def test_press_fallback_resolves_handle_at_the_theme_ratio(self):
        theme = scaled_theme()
        slider = SliderControl(
            "s", Rect(0, 0, 400, 40), LayoutAxis.HORIZONTAL,
            minimum=0.0, maximum=100.0, value=50.0,
        )
        handle = slider.handle_rect(theme)
        # Without a draw the press falls back to the geometry — which must be the
        # resolved thumb, not the design-size one the painted thumb sits inside.
        point = (handle.x + handle.width // 2, handle.y + handle.height // 2)
        self.assertTrue(slider._press_hits_handle(point, theme))

    def test_press_fallback_at_identity(self):
        theme = probe.theme()
        slider = SliderControl(
            "s", Rect(0, 0, 400, 40), LayoutAxis.HORIZONTAL,
            minimum=0.0, maximum=100.0, value=50.0,
        )
        handle = slider.handle_rect(theme)
        point = (handle.x + handle.width // 2, handle.y + handle.height // 2)
        self.assertTrue(slider._press_hits_handle(point, theme))


class TestNotificationThumbProjectionAtDisplayScale(unittest.TestCase):
    def test_thumb_ratio_projects_the_design_offset(self):
        theme = scaled_theme()
        center = NotificationCenter()
        for i in range(20):
            center.add(NotificationRecord(message=f"note {i}"))
        panel = NotificationPanelControl("np", Rect(0, 0, 500, 600), center)
        panel._scroll_offset = 200  # design pixels
        handle = panel._scrollbar_handle_rect(theme)
        _row_h, _header_h, _pad, sb_w = panel._metrics(theme)
        lr = panel._list_rect(theme)
        total = panel._total_height(theme)
        handle_h = max(sb_w, int(lr.height * lr.height / max(1, total)))
        travel = max(1, lr.height - handle_h)
        # the design offset projects into the physical space the bar is measured in
        expected_ratio = (200 * 2) / max(1, total - lr.height)
        expected_y = lr.y + int(min(max(expected_ratio, 0.0), 1.0) * travel)
        self.assertAlmostEqual(handle.y, expected_y, delta=2)

    def test_wheel_scroll_clamps_against_the_design_travel(self):
        theme = scaled_theme()
        center = NotificationCenter()
        for i in range(20):
            center.add(NotificationRecord(message=f"note {i}"))
        panel = NotificationPanelControl("np", Rect(0, 0, 500, 600), center)
        app = probe.StubApp()
        panel.handle_event(probe.event(EventType.MOUSE_WHEEL, (200, 300), wheel_y=-3.0), app, theme)
        # design travel: 20 * 60 - (600 - 64) / 2 = 1200 - 268 = 932; the offset
        # survives the clamp (the themeless clamp measured design metrics against
        # the physical rect)
        self.assertGreater(panel._scroll_offset, 0)
        self.assertLessEqual(panel._scroll_offset, 932)


class TestScrollViewThumbAtDisplayScale(unittest.TestCase):
    """The thumb proportion is computed in rect space — the space the scroll
    model, the wheel and the drag all use.

    Features resolve the content size at app scale while the rect carries the
    window zoom on top; the old handle formula recovered a design viewport
    from the draw ratio but left the content in its authored space, so at
    scene level with display scale != 1 the thumb came out half the correct
    proportion (and the offset denominator disagreed with the clamp).
    """

    def _view(self) -> ScrollViewControl:
        # Rect-space content (the demo contract): viewport 280, content 480.
        return ScrollViewControl("sv", Rect(0, 0, 400, 280), content_height=480)

    def test_thumb_proportion_at_display_scale(self):
        theme = scaled_theme()
        view = self._view()
        view.set_scroll(y=10**6)
        handle = view._scrollbar_y_handle_rect(theme)
        track = view._scrollbar_y_track_rect(theme)
        self.assertIsNotNone(handle)
        self.assertIsNotNone(track)
        # 280 * 280 / 480 = 163 physical px (the old formula gave the halved 80)
        self.assertAlmostEqual(handle.height, 163, delta=2)
        # at the scroll end the thumb is flush with the track's end
        self.assertEqual(track.bottom - handle.bottom, 0)

    def test_thumb_proportion_at_identity(self):
        theme = probe.theme()
        view = self._view()
        view.set_scroll(y=10**6)
        handle = view._scrollbar_y_handle_rect(theme)
        track = view._scrollbar_y_track_rect(theme)
        self.assertAlmostEqual(handle.height, 163, delta=2)
        self.assertEqual(track.bottom - handle.bottom, 0)


class TestChipEdgePadAtDisplayScale(unittest.TestCase):
    def test_first_chip_uses_resolved_edge_pad(self):
        theme = scaled_theme()
        chip = ChipInputControl("ci", Rect(0, 0, 400, 40), ["alpha", "beta"])
        # design 4 x 2
        self.assertEqual(chip._chip_layout(theme)[0].x, 8)

    def test_first_chip_at_identity(self):
        theme = probe.theme()
        chip = ChipInputControl("ci", Rect(0, 0, 400, 40), ["alpha", "beta"])
        self.assertEqual(chip._chip_layout(theme)[0].x, 4)


class TestRichLabelPaddingAtDisplayScale(unittest.TestCase):
    def test_line_x_uses_resolved_padding(self):
        theme = scaled_theme()
        label = RichLabelControl("rl", Rect(0, 0, 400, 100), "hello")
        # design 6 x 2
        self.assertEqual(label._x_for_line(50, theme), 12)

    def test_line_x_at_identity(self):
        theme = probe.theme()
        label = RichLabelControl("rl", Rect(0, 0, 400, 100), "hello")
        self.assertEqual(label._x_for_line(50, theme), 6)


class TestStatusBarSeparatorAtDisplayScale(unittest.TestCase):
    def _bar(self) -> StatusBarControl:
        return StatusBarControl("sb", Rect(0, 0, 400, 30), [
            StatusSlot("a", "A", width=100),
            StatusSlot("b", "B", width=100),
        ])

    def test_separator_and_border_resolve_at_display_scale(self):
        theme = scaled_theme()
        bar = self._bar()
        surface = pygame.Surface((400, 30))
        surface.fill((5, 5, 5))
        bar.draw(surface, theme)
        # inset 4; slot a spans 4..104; the 2px separator sits at 104..105
        self.assertEqual(tuple(surface.get_at((104, 15))[:3]), theme.dark)
        self.assertEqual(tuple(surface.get_at((105, 15))[:3]), theme.dark)
        self.assertEqual(tuple(surface.get_at((106, 15))[:3]), theme.medium)
        # the top hairline resolves to 2px
        self.assertEqual(tuple(surface.get_at((200, 0))[:3]), theme.dark)
        self.assertEqual(tuple(surface.get_at((200, 1))[:3]), theme.dark)
        self.assertEqual(tuple(surface.get_at((200, 2))[:3]), theme.medium)

    def test_separator_and_border_at_identity(self):
        theme = probe.theme()
        bar = self._bar()
        surface = pygame.Surface((400, 30))
        surface.fill((5, 5, 5))
        bar.draw(surface, theme)
        # inset 2; slot a spans 2..102; the 1px separator sits at 102
        self.assertEqual(tuple(surface.get_at((102, 15))[:3]), theme.dark)
        self.assertEqual(tuple(surface.get_at((103, 15))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((200, 0))[:3]), theme.dark)
        self.assertEqual(tuple(surface.get_at((200, 1))[:3]), theme.medium)


class TestInspectorScrollbarAtDisplayScale(unittest.TestCase):
    """The inspector's scrollbar event path resolves its geometry through the
    theme (same defect class as the virtualized lists: the themeless helpers
    compare a design total against the physical viewport, hide the bar and
    clamp the wheel to zero)."""

    def _panel(self, rows: int = 10) -> PropertyInspectorPanel:
        panel = PropertyInspectorPanel("props", Rect(0, 0, 300, 280), None)
        panel._rows = [_InspectorRow(is_header=False, prop=None) for _ in range(rows)]
        return panel

    def test_scrollbar_press_starts_drag_at_display_scale(self):
        theme = scaled_theme()
        panel = self._panel()
        # design total 10 * 24 = 240; design viewport 280 / 2 = 140 -> bar shown
        handle = panel._scrollbar_handle_rect(theme)
        self.assertIsNotNone(handle)
        click(panel, (handle.x + handle.width // 2, handle.y + handle.height // 2), theme=theme)
        self.assertTrue(panel._scrollbar_dragging)

    def test_wheel_scrolls_at_display_scale(self):
        theme = scaled_theme()
        panel = self._panel()
        panel.handle_event(
            probe.event(EventType.MOUSE_WHEEL, (150, 140), wheel_y=-3.0),
            probe.StubApp(), theme,
        )
        # 3 notches * 24 design rows; the themeless clamp measured design
        # metrics against the physical rect and zeroed the offset
        self.assertGreater(panel._scroll_offset, 0)
        self.assertLessEqual(panel._scroll_offset, 10 * 24 - 140)

    def test_scrollbar_geometry_at_identity(self):
        theme = probe.theme()
        panel = self._panel()
        # design total 240 <= viewport 280 -> no bar, exactly as before
        self.assertIsNone(panel._scrollbar_handle_rect(theme))
        panel.handle_event(
            probe.event(EventType.MOUSE_WHEEL, (150, 140), wheel_y=-3.0),
            probe.StubApp(), theme,
        )
        self.assertEqual(panel._scroll_offset, 0)


class TestTextAreaChromeAtDisplayScale(unittest.TestCase):
    """Text-area padding and border resolve through the theme (same class as
    text input: the font scales, the raw design insets do not)."""

    def test_char_pixel_origin_resolves_padding(self):
        theme = scaled_theme()
        ta = TextAreaControl("ta", Rect(0, 0, 400, 100), "hello world")
        x, y = ta.get_pixel_for_char_index(0, theme)
        # design 6/4 x 2
        self.assertEqual((x, y), (12, 8))

    def test_char_pixel_origin_at_identity(self):
        theme = probe.theme()
        ta = TextAreaControl("ta", Rect(0, 0, 400, 100), "hello world")
        x, y = ta.get_pixel_for_char_index(0, theme)
        self.assertEqual((x, y), (6, 4))

    def test_border_is_two_px_at_display_scale(self):
        theme = scaled_theme()
        ta = TextAreaControl("ta", Rect(0, 0, 400, 100), "hello")
        surface = pygame.Surface((400, 100))
        surface.fill((5, 5, 5))
        ta.draw(surface, theme)
        # unfocused border = medium over the light background; 2px at scale 2
        self.assertEqual(tuple(surface.get_at((0, 50))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((1, 50))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((2, 50))[:3]), theme.light)

    def test_border_is_one_px_at_identity(self):
        theme = probe.theme()
        ta = TextAreaControl("ta", Rect(0, 0, 400, 100), "hello")
        surface = pygame.Surface((400, 100))
        surface.fill((5, 5, 5))
        ta.draw(surface, theme)
        self.assertEqual(tuple(surface.get_at((0, 50))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((1, 50))[:3]), theme.light)


class TestTextInputChromeAtDisplayScale(unittest.TestCase):
    """Text-input padding and border resolve through the theme.

    The font scales (glyph widths physical) while the raw design padding left
    text/cursor 4px from the edge at 4K and the hairline border stayed 1px.
    """

    def test_char_pixel_origin_resolves_padding(self):
        theme = scaled_theme()
        ti = TextInputControl("ti", Rect(0, 0, 400, 40), "hello")
        x, _y = ti.get_pixel_for_char_index(0, theme)
        # design 4 x 2
        self.assertEqual(x, 8)

    def test_char_pixel_origin_at_identity(self):
        theme = probe.theme()
        ti = TextInputControl("ti", Rect(0, 0, 400, 40), "hello")
        x, _y = ti.get_pixel_for_char_index(0, theme)
        self.assertEqual(x, 4)

    def test_border_is_two_px_at_display_scale(self):
        theme = scaled_theme()
        ti = TextInputControl("ti", Rect(0, 0, 400, 40), "hello")
        surface = pygame.Surface((400, 40))
        surface.fill((5, 5, 5))
        ti.draw(surface, theme)
        # unfocused border = medium; design 1px resolves to 2px
        self.assertEqual(tuple(surface.get_at((0, 20))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((1, 20))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((2, 20))[:3]), theme.background)

    def test_border_is_one_px_at_identity(self):
        theme = probe.theme()
        ti = TextInputControl("ti", Rect(0, 0, 400, 40), "hello")
        surface = pygame.Surface((400, 40))
        surface.fill((5, 5, 5))
        ti.draw(surface, theme)
        self.assertEqual(tuple(surface.get_at((0, 20))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((1, 20))[:3]), theme.background)


class TestTabBorderWidthsAtDisplayScale(unittest.TestCase):
    """Hairline borders resolve through the theme's draw ratio.

    A 1px design border stays 1 physical px at 4K while every metric around it
    doubles — the same defect class as the command palette frame.
    """

    def _drawn(self, theme):
        tabs = TabControl(
            "tabs", Rect(0, 0, 400, 300),
            [TabItem("a", "Input"), TabItem("b", "Display")],
            selected_key="a",
        )
        surface = pygame.Surface((400, 300))
        surface.fill((5, 5, 5))
        tabs.draw(surface, theme)
        return tabs, surface

    def test_unselected_tab_border_is_two_px_at_display_scale(self):
        theme = scaled_theme()
        tabs, surface = self._drawn(theme)
        tab_rects, _rows = tabs._tab_layout(theme)
        rect = tab_rects[1]  # unselected "Display"
        x = rect.left + 2
        # design 1px border resolves to 2px: the last two rows are medium,
        # the row above is the strip background (dark).
        self.assertEqual(tuple(surface.get_at((x, rect.bottom - 1))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((x, rect.bottom - 2))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((x, rect.bottom - 3))[:3]), theme.dark)

    def test_outer_border_is_two_px_at_display_scale(self):
        theme = scaled_theme()
        tabs, surface = self._drawn(theme)
        r = tabs.rect
        # left edge inside the content area: 2px of medium, then background
        self.assertEqual(tuple(surface.get_at((r.left, r.bottom - 10))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((r.left + 1, r.bottom - 10))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((r.left + 2, r.bottom - 10))[:3]), theme.background)

    def test_borders_at_identity(self):
        theme = probe.theme()
        tabs, surface = self._drawn(theme)
        tab_rects, _rows = tabs._tab_layout(theme)
        rect = tab_rects[1]
        x = rect.left + 2
        self.assertEqual(tuple(surface.get_at((x, rect.bottom - 1))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((x, rect.bottom - 2))[:3]), theme.dark)
        r = tabs.rect
        self.assertEqual(tuple(surface.get_at((r.left, r.bottom - 10))[:3]), theme.medium)
        self.assertEqual(tuple(surface.get_at((r.left + 1, r.bottom - 10))[:3]), theme.background)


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


class TestDockWorkspacePanelAtDisplayScale(unittest.TestCase):
    """Dock tab hit rects must match the painted tab rects.

    Regression (4K report): ``handle_event`` called the themeless ``_tab_rects``,
    so at display scale the hit rects were the 32px design height while the
    painted tabs were 64px -- clicks on the bottom half of every tab missed
    (the user's "selection is inconsistent at 4K").
    """

    def _panel(self) -> DockWorkspacePanel:
        workspace = DockWorkspace(DockTabs("t", [DockPane("a", "A"), DockPane("b", "B")]))
        return DockWorkspacePanel("dock", Rect(0, 0, 600, 64), workspace)

    def test_click_bottom_half_of_drawn_tab_switches_pane(self):
        theme = scaled_theme()
        panel = self._panel()
        drawn = panel._tab_rects(panel._active_tabs(), theme)
        self.assertEqual(drawn[1].height, 64)
        tab = drawn[1]
        click(panel, (tab.x + tab.width // 2, tab.bottom - 2), theme=theme)
        self.assertEqual(panel.active_pane_id, "b")

    def test_click_bottom_half_at_identity(self):
        theme = probe.theme()
        panel = self._panel()
        drawn = panel._tab_rects(panel._active_tabs(), theme)
        tab = drawn[1]
        click(panel, (tab.x + tab.width // 2, tab.bottom - 2), theme=theme)
        self.assertEqual(panel.active_pane_id, "b")


class TestScrollViewChildForwardThemeAtDisplayScale(unittest.TestCase):
    """PD-16: the scroll view must hand the event theme to embedded children.

    Production dispatch threads the theme down to the scroll view, but the
    child-forwarding loop dropped it. The embedded list then mapped the
    pointer with DESIGN row heights over painted (resolved) rows, so hover
    landed on the wrong item and the error grew with depth.
    """

    def _view_and_list(self, content_h: int):
        items = [ListItem(label=f"Item {i}", value=i) for i in range(10)]
        sv = ScrollViewControl(
            "sv", Rect(0, 0, 400, 200),
            content_width=400, content_height=content_h, scroll_y=True,
        )
        inner = ListViewControl(
            "inner", Rect(0, 0, 400, content_h), items,
            row_height=24, show_scrollbar=False,
        )
        sv.add(inner, content_x=0, content_y=0)
        sv.set_content_size(400, content_h)
        return sv, inner

    def test_embedded_list_hover_matches_painted_rows(self):
        theme = scaled_theme()
        app = probe.StubApp()
        app.theme = theme
        sv, inner = self._view_and_list(480)  # 10 design rows of 24px, painted at 48px
        drawn_h = inner._draw_row_height(theme)
        self.assertEqual(drawn_h, 48)
        # pointer over painted row 3; design-height math would map it to row 7
        point = (inner.rect.x + 10, inner.rect.y + 3 * drawn_h + drawn_h // 2)
        sv.handle_event(probe.event(EventType.MOUSE_MOTION, point), app, theme)
        self.assertEqual(inner._hovered_index, 3)

    def test_identity_scale_unchanged(self):
        theme = probe.theme()
        app = probe.StubApp()
        app.theme = theme
        sv, inner = self._view_and_list(240)
        point = (inner.rect.x + 10, inner.rect.y + 5 * 24 + 12)
        sv.handle_event(probe.event(EventType.MOUSE_MOTION, point), app, theme)
        self.assertEqual(inner._hovered_index, 5)


class TestMenuStripFlyoutScaleAtDisplayScale(unittest.TestCase):
    """PD-17: a strip built without an app must still scale its flyout.

    ``_strip_scale`` is read from ``app.virtual_resolution`` at construction;
    a strip built app-less (embedded chrome like the controls demo tab) keeps
    1.0 there, so the flyout stayed at design pixels under a resolved bar on
    a 4K session.
    """

    def _strip(self, bar_h: int) -> MenuStripControl:
        strip = MenuStripControl(
            "demo_menu",
            [MenuEntry("File", items=[ContextMenuItem("New"), ContextMenuItem("Quit")])],
        )
        strip.set_rect(Rect(0, 0, 400, bar_h))
        return strip

    def test_flyout_rows_resolve_with_the_app_display_scale(self):
        theme = scaled_theme()
        app = probe.StubApp()
        app.theme = theme
        app.virtual_resolution = VirtualResolution.for_display((3840, 2160), (1920, 1080))
        strip = self._strip(56)  # the page reserves the resolved bar height
        er = strip._entry_rects(theme)
        strip._open_flyout(0, app, er)
        rect = strip._open_flyout_rect
        self.assertIsNotNone(rect)
        # two design rows of 26px at scale 2.0 must clear 104px; the
        # design-sized flyout (scale 1.0) measures ~60px
        self.assertGreaterEqual(rect.height, 2 * 52)

    def test_identity_display_scale_unchanged(self):
        theme = probe.theme()
        app = probe.StubApp()
        app.theme = theme
        strip = self._strip(28)
        er = strip._entry_rects(theme)
        strip._open_flyout(0, app, er)
        rect = strip._open_flyout_rect
        self.assertIsNotNone(rect)
        self.assertLess(rect.height, 2 * 52)


class TestCompositePageFontChannelAtDisplayScale(unittest.TestCase):
    """PD-18: the demo's scroll rows carry LabelControl.font_size — a DESIGN
    channel the control resolves once at draw. The page pre-resolved it
    through the host virtual resolution, so the draw resolved twice and the
    4K text came out at 4x the 1080p point size.
    """

    def test_scroll_row_font_size_is_design_valued_at_4k(self):
        host = SimpleNamespace(
            virtual_resolution=VirtualResolution.for_display((3840, 2160), (1920, 1080))
        )
        page_4k = CompositePage(Rect(0, 0, 1200, 800), caption="Composite", host=host)
        page_identity = CompositePage(Rect(0, 0, 1200, 800), caption="Composite")
        # the design channel stays design-valued at every display scale
        self.assertEqual(
            page_4k.scroll_rows[0].font_size, page_identity.scroll_rows[0].font_size
        )
        # the row rect (rect space) still resolves with the host scale
        self.assertGreater(
            page_4k.scroll_rows[0].rect.height, page_identity.scroll_rows[0].rect.height
        )


if __name__ == "__main__":
    unittest.main()
