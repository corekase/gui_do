"""Hover clears when the pointer leaves a window or moves to its titlebar.

A window refuses pointer events whose position falls outside its rect
(``WindowControl._accepts_event_scope``) or outside its content rect — the
titlebar (``WindowControl._accepts_content_scope``) — so its content controls
never receive the motion that would clear their hover. Without a reconcile at
the refusal points, a control hovered when the pointer jumped out of either
region keeps its hover visual. This is the stuck-hover regression reported for
the mandelbrot Reset button when the pointer moved quickly to the life window
(and the same defect at the content/titlebar boundary).
"""

import unittest

import pygame
from pygame import Rect

from gui_do import GuiApplication
from gui_do.controls.chrome.window_control import WindowControl
from gui_do.controls.composite.panel_control import PanelControl
from gui_do.controls.input.button_control import ButtonControl
from gui_do.events.gui_event import EventType, GuiEvent


pygame.init()


class _SceneRoot(PanelControl):
    """Plain panel used as the scene root (never a task panel)."""

    def is_task_panel(self) -> bool:
        return False


def _motion(pos: tuple[int, int]) -> GuiEvent:
    return GuiEvent(
        kind=EventType.MOUSE_MOTION,
        type=pygame.MOUSEMOTION,
        pos=(int(pos[0]), int(pos[1])),
        rel=(0, 0),
    )


class TestWindowHoverLeaveReconcile(unittest.TestCase):
    def _build(self):
        app = GuiApplication(pygame.Surface((400, 300)))
        panel = _SceneRoot("root", Rect(0, 0, 400, 300))
        app.scene.add(panel)
        window = WindowControl("win", (200, 150), "Win")
        panel.add(window)
        # Content button below the titlebar (window content starts at y=24).
        button = ButtonControl("btn", Rect(10, 40, 80, 30), "Reset")
        window.add(button)
        return app, panel, button

    @staticmethod
    def _dispatch(panel: PanelControl, event: GuiEvent, app: GuiApplication) -> bool:
        """Drive one event through the panel the way ``Scene.dispatch`` does."""
        if panel.on_event_capture(event, app):
            return True
        return panel.handle_event(event, app)

    def test_motion_over_button_hovers_it(self):
        app, panel, button = self._build()
        self._dispatch(panel, _motion((50, 55)), app)
        self.assertTrue(button.hovered, "the button hovers while the pointer is over it")

    def test_pointer_leaving_window_clears_descendant_hover(self):
        app, panel, button = self._build()
        self._dispatch(panel, _motion((50, 55)), app)
        self.assertTrue(button.hovered, "the button hovers while the pointer is over it")

        # A quick jump straight out of the window (the user's repro): one motion
        # event landing outside the window rect. The window refuses it, so the
        # button must drop its hover instead of keeping it stuck.
        self._dispatch(panel, _motion((300, 250)), app)
        self.assertFalse(button.hovered, "hover must clear when the pointer leaves the window")

    def test_pointer_moving_to_titlebar_clears_content_hover(self):
        app, panel, button = self._build()
        self._dispatch(panel, _motion((50, 55)), app)
        self.assertTrue(button.hovered, "the button hovers while the pointer is over it")

        # Jump from the content button up to the titlebar (inside the window
        # rect, outside the content rect). The window refuses content scope
        # here, so the button must drop its hover instead of keeping it stuck.
        self._dispatch(panel, _motion((50, 10)), app)
        self.assertFalse(button.hovered, "hover must clear when the pointer moves to the titlebar")

    def test_rehover_after_leaving_still_works(self):
        app, panel, button = self._build()
        self._dispatch(panel, _motion((50, 55)), app)
        self._dispatch(panel, _motion((300, 250)), app)
        self.assertFalse(button.hovered, "leaving the window clears the hover")
        self._dispatch(panel, _motion((50, 55)), app)
        self.assertTrue(button.hovered, "the button hovers again when the pointer returns")


if __name__ == "__main__":
    unittest.main()
