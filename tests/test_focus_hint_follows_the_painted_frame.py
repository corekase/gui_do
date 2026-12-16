"""The focus hint must follow the frame its window is actually painted in.

A window's open/close animation composites the window from a natural-size buffer scaled
by the transition progress, so during the animation the window paints smaller than its
settled rect. The hint used to map with the render zoom only, so it stayed full size
while the window grew.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.focus.focus_visualizer import FocusVisualizer


class _StubTransition:
    """Minimal transition controller: reports a fixed painted rect."""

    def __init__(self, rect: Rect) -> None:
        self.is_active = True
        self._rect = Rect(rect)

    def painted_rect(self) -> Rect:
        return Rect(self._rect)


class _StubWindow:
    def __init__(self, rect: Rect, painted: Rect | None = None, zoom: float = 1.0) -> None:
        self.rect = Rect(rect)
        self.zoom = float(zoom)
        self.parent = None
        self.visibility_transition_controller = _StubTransition(painted) if painted else None

    def is_window(self) -> bool:
        return True

    @property
    def display_rect(self) -> Rect:
        zoom = float(self.zoom)
        return pygame.Rect(
            self.rect.x,
            self.rect.y,
            max(1, round(self.rect.width * zoom)),
            max(1, round(self.rect.height * zoom)),
        )

    @property
    def painted_rect(self):
        controller = self.visibility_transition_controller
        if controller is not None:
            rect = controller.painted_rect()
            if rect is not None:
                return pygame.Rect(rect)
        return self.display_rect

    @property
    def painted_scale(self) -> float:
        return float(self.painted_rect.width) / float(max(1, self.rect.width))


class _StubNode:
    def __init__(self, window: _StubWindow, rect: Rect) -> None:
        self.parent = window
        self.rect = Rect(rect)
        self.visible = True

    def is_window(self) -> bool:
        return False


class TestFocusHintFollowsThePaintedFrame(unittest.TestCase):
    def setUp(self) -> None:
        pygame.init()
        self.visualizer = FocusVisualizer(app=None)

    def test_hint_halves_while_the_window_grows(self) -> None:
        window = _StubWindow(Rect(100, 50, 400, 300), painted=Rect(300, 200, 200, 150))
        node = _StubNode(window, Rect(140, 90, 120, 40))
        hint = self.visualizer._screen_rect_for(node, node.rect)
        # 0.5 scale: offset from the window origin halves, and so does the node's size
        self.assertEqual(hint.width, 60)
        self.assertEqual(hint.height, 20)
        self.assertEqual(hint.left, 300 + (140 - 100) // 2)
        self.assertEqual(hint.top, 200 + (90 - 50) // 2)

    def test_settled_window_uses_the_render_zoom(self) -> None:
        window = _StubWindow(Rect(100, 50, 400, 300), painted=None, zoom=0.5)
        node = _StubNode(window, Rect(140, 90, 120, 40))
        hint = self.visualizer._screen_rect_for(node, node.rect)
        self.assertEqual(hint.width, 60)
        self.assertEqual(hint.left, 100 + (140 - 100) // 2)

    def test_window_hint_uses_the_painted_rect_while_growing(self) -> None:
        window = _StubWindow(Rect(100, 50, 400, 300), painted=Rect(250, 180, 200, 150))
        hint = self.visualizer._screen_rect_for(window, window.rect)
        self.assertEqual(tuple(hint), (250, 180, 200, 150))


if __name__ == "__main__":
    unittest.main()
