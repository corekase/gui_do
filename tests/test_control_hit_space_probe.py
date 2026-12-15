"""Clicking real controls inside a zoomed window (the class gate for sub-controls).

The tab bar, toolbar, breadcrumb and chip input all lay out interactive sub-rects.
This module drives them through the window's own zoomed draw and pointer mapping at
ratios below 1, so a control that derives hit geometry from the wrong space fails
here instead of in the demo.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.controls.chrome.toolbar_control import ToolbarControl, ToolbarItem
from gui_do.controls.data.tab_control import TabControl, TabItem
from gui_do.controls.display.breadcrumb_control import BreadcrumbControl, BreadcrumbItem
from gui_do.controls.input.chip_input_control import ChipInputControl
from gui_do.events.gui_event import EventType
from tests import scaling_probe as probe

pygame.init()
pygame.display.set_mode((1, 1))

ZOOMS = (0.5, 0.35)
TABS = (("input", "Input"), ("display", "Display"), ("chrome", "Chrome"))


class _Stack:
    """A window holding the sub-controls, drawn at a render ratio."""

    def __init__(self, zoom: float) -> None:
        self.theme = probe.theme()
        self.zoom = zoom
        self.fired: list[str] = []
        self.window = probe.make_window(zoom, size=(1536, 864))
        self.tabs = TabControl(
            "tabs", Rect(220, 144, 700, 34), items=[TabItem(key, label) for key, label in TABS]
        )
        self.toolbar = ToolbarControl(
            "tb",
            Rect(220, 200, 700, 30),
            items=[
                ToolbarItem("New", on_click=lambda: self.fired.append("new")),
                ToolbarItem("Open", on_click=lambda: self.fired.append("open")),
            ],
        )
        self.crumb = BreadcrumbControl(
            "bc",
            Rect(220, 250, 700, 24),
            items=[
                BreadcrumbItem("Home", on_click=lambda item: self.fired.append(item.label)),
                BreadcrumbItem("gui_do"),
            ],
        )
        self.chips = ChipInputControl("chips", Rect(220, 290, 700, 36), values=["python", "pygame"])
        for control in (self.tabs, self.toolbar, self.crumb, self.chips):
            self.window.add_child(control)
        self.draw()

    def draw(self) -> None:
        probe.draw(self.window, self.theme)

    def window_point(self, drawn_rect: Rect) -> tuple[int, int]:
        """The window-space point a click on *drawn_rect* (canvas space) becomes."""
        screen = probe.screen_point_for(self.window, drawn_rect, self.zoom)
        return probe.window_point_for(self.window, screen, self.zoom)

    def press(self, control, drawn_rect: Rect, kind: EventType = EventType.MOUSE_BUTTON_DOWN) -> bool:
        point = self.window_point(drawn_rect)
        return bool(control.handle_event(probe.event(kind, point), None, self.theme))


class TestSubControlClicksAtZoom(unittest.TestCase):
    def test_tab_bar_click_selects_the_painted_tab(self):
        for zoom in ZOOMS:
            for index, (key, _label) in enumerate(TABS):
                stack = _Stack(zoom)
                stack.tabs.select(TABS[0][0])
                self.assertTrue(stack.press(stack.tabs, stack.tabs._tab_rects[index]), f"zoom {zoom}")
                self.assertEqual(key, stack.tabs.selected_key, f"{key} at zoom {zoom}")

    def test_toolbar_button_press_and_release_fires(self):
        for zoom in ZOOMS:
            stack = _Stack(zoom)
            drawn = stack.toolbar._hit_rects[1]
            self.assertTrue(stack.press(stack.toolbar, drawn))
            self.assertTrue(stack.press(stack.toolbar, drawn, EventType.MOUSE_BUTTON_UP))
            self.assertIn("open", stack.fired, f"zoom {zoom}")

    def test_breadcrumb_click_navigates(self):
        for zoom in ZOOMS:
            stack = _Stack(zoom)
            self.assertTrue(stack.press(stack.crumb, stack.crumb._hit_rects[0]))
            self.assertIn("Home", stack.fired, f"zoom {zoom}")

    def test_chip_close_click_removes_the_chip(self):
        for zoom in ZOOMS:
            stack = _Stack(zoom)
            self.assertTrue(stack.press(stack.chips, stack.chips._chip_close_rects[1]))
            self.assertEqual(["python"], stack.chips.values, f"zoom {zoom}")


if __name__ == "__main__":
    unittest.main()
