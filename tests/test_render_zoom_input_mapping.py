"""Render zoom: pointer routing follows the scaled window, not its natural rect."""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.controls.base.ui_node import UiNode
from gui_do.controls.chrome.window_control import WindowControl
from gui_do.events.gui_event import EventType, GuiEvent


class _Recorder(UiNode):
    def __init__(self, rect: Rect) -> None:
        super().__init__("recorder", Rect(0, 0, 1, 1))
        self.rect = Rect(rect)
        self.seen: list[tuple[int, int]] = []

    def handle_event(self, event, app, theme=None) -> bool:
        if event.pos is not None:
            self.seen.append(tuple(event.pos))
        return True


class TestRenderZoomInput(unittest.TestCase):
    def _window(self, zoom: float):
        window = WindowControl("w", (400, 300), "W")
        window.rect = Rect(0, 0, 400, 300)
        window.zoom = zoom
        child = _Recorder(Rect(100, 100, 100, 100))
        window.add_child(child)
        return window, child

    def test_window_reports_display_geometry(self):
        window, _child = self._window(0.5)
        self.assertEqual((200, 150), tuple(window.display_rect.size))
        window.zoom = 1.0
        self.assertEqual((400, 300), tuple(window.display_rect.size))

    def test_click_on_scaled_window_maps_into_natural_space(self):
        window, child = self._window(0.5)
        # A click at display width 50/100 is natural 100/200 inside the child.
        display_point = (75, 75)
        event = GuiEvent(kind=EventType.MOUSE_BUTTON_DOWN, type=0, pos=display_point, button=1)

        window.handle_event(event, app=None)

        self.assertEqual([(150, 150)], child.seen, "child must receive natural coordinates")
        self.assertEqual(display_point, event.pos, "the caller's event must be restored")

    def test_motion_delta_is_mapped_back(self):
        window, child = self._window(0.5)
        event = GuiEvent(
            kind=EventType.MOUSE_MOTION, type=0, pos=(50, 50), rel=(10, 4), raw_rel=(10, 4)
        )

        window.handle_event(event, app=None)

        self.assertEqual([(100, 100)], child.seen)
        self.assertEqual((10, 4), event.rel, "the caller's event must be restored")


if __name__ == "__main__":
    unittest.main()
