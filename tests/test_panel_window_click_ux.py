"""Window click navigation: shrunken windows focus, full-size windows receive the click.

* A press on a window that is not drawn at 100% selects it (focus + re-tile) and
  is consumed, so a small control under the cursor never receives it.
- A press on a full-scale (focused) window keeps normal behaviour: titlebar
  drags start, content clicks reach the controls, and no re-tile happens.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do import GuiApplication
from gui_do.controls.base.ui_node import UiNode
from gui_do.controls.chrome.window_control import WindowControl
from gui_do.controls.composite.panel_control import PanelControl
from gui_do.controls.input.button_control import ButtonControl
from gui_do.events.gui_event import EventType, GuiEvent

SIZES = {
    "systems": (1536, 864),
    "life": (620, 656),
    "mandel": (676, 644),
}


class _Probe(UiNode):
    """Content child that records whether a left press reached it."""

    def __init__(self, window: WindowControl) -> None:
        super().__init__(f"{window.control_id}__probe", Rect(window.rect))
        self.presses = 0
        self.releases = 0

    def handle_event(self, _event: GuiEvent, _app, theme=None) -> bool:
        if _event.is_mouse_down(1):
            self.presses += 1
            return True
        if _event.is_mouse_up(1):
            self.releases += 1
            return True
        return False


def _mouse_down(pos: tuple[int, int]) -> GuiEvent:
    return GuiEvent(
        kind=EventType.MOUSE_BUTTON_DOWN,
        type=pygame.MOUSEBUTTONDOWN,
        pos=(int(pos[0]), int(pos[1])),
        raw_pos=(int(pos[0]), int(pos[1])),
        button=1,
    )


def _mouse_up(pos: tuple[int, int]) -> GuiEvent:
    return GuiEvent(
        kind=EventType.MOUSE_BUTTON_UP,
        type=pygame.MOUSEBUTTONUP,
        pos=(int(pos[0]), int(pos[1])),
        raw_pos=(int(pos[0]), int(pos[1])),
        button=1,
    )


def _build() -> tuple[GuiApplication, PanelControl, dict[str, WindowControl]]:
    app = GuiApplication(pygame.Surface((1920, 1080)))
    panel = GuiControlRoot("root", pygame.Rect(0, 0, 1920, 1080))
    app.scene.add(panel)
    windows: dict[str, WindowControl] = {}
    for control_id, size in SIZES.items():
        window = WindowControl(control_id, size, control_id)
        panel.add(window)
        windows[control_id] = window
    app.set_window_layout_enabled(True)
    app.tile_windows(force=True, immediate=True)
    app.tweens.update(1.0)
    # Focus the large window: it becomes the 100% main window, peers shrink.
    app.raise_window(windows["systems"])
    app.tweens.update(1.0)
    return app, panel, windows


class GuiControlRoot(PanelControl):
    """Panel used as the scene root in these tests."""

    def is_task_panel(self) -> bool:
        return False


def _attach_probe(window: WindowControl) -> _Probe:
    probe = _Probe(window)
    window.add(probe)
    return probe


def _layout_state(windows: dict[str, WindowControl]) -> dict[str, tuple[tuple[int, ...], float]]:
    return {
        control_id: (tuple(window.rect), round(float(window.zoom), 6))
        for control_id, window in windows.items()
    }


class TestWindowClickNavigation(unittest.TestCase):
    def test_press_on_scaled_window_body_focuses_and_consumes(self):
        app, panel, windows = _build()
        life = windows["life"]
        probe = _attach_probe(life)
        self.assertLess(life.zoom, 1.0, "life starts as a shrunken peer")

        event = _mouse_down(life.display_rect.center)
        consumed = panel.on_event_capture(event, app)

        self.assertTrue(consumed)
        self.assertTrue(event.default_prevented)
        self.assertTrue(event.propagation_stopped)
        self.assertIs(app.window_tiling.focused_window, life)
        self.assertIsNone(panel._drag_window, "a focus press must not start a drag")
        self.assertEqual(probe.presses, 0, "the press must not reach the window contents")

        app.tweens.update(1.0)
        self.assertEqual(life.zoom, 1.0)
        self.assertLess(windows["systems"].zoom, 1.0, "the previous main shrinks to a peer")

    def test_navigation_focus_clears_hovered_controls(self):
        app, panel, windows = _build()
        life = windows["life"]
        self.assertLess(life.zoom, 1.0)
        button = ButtonControl(
            "life_content_button",
            Rect(life.rect.x + 12, life.rect.y + life.titlebar_height + 12, 90, 26),
            "Action",
        )
        life.add(button)
        button.hovered = True
        life._hide_control_button.hovered = True

        consumed = panel.on_event_capture(_mouse_down(life.display_rect.center), app)

        self.assertTrue(consumed)
        self.assertFalse(button.hovered, "a scaled window's control must drop its hover")
        self.assertFalse(
            life._hide_control_button.hovered,
            "the titlebar control must drop its hover too",
        )

    def test_navigation_press_and_release_are_both_swallowed(self):
        app, panel, windows = _build()
        life = windows["life"]
        probe = _attach_probe(life)
        self.assertLess(life.zoom, 1.0)
        point = life.display_rect.center

        self.assertTrue(panel.on_event_capture(_mouse_down(point), app))
        self.assertTrue(panel.on_event_capture(_mouse_up(point), app))
        self.assertEqual(probe.presses, 0)
        self.assertEqual(probe.releases, 0, "no orphan release may reach the window")

        # The swallowed gesture does not poison the next click: once life is the
        # focused 100% window, pressing its body reaches the contents.
        app.tweens.update(1.0)
        self.assertEqual(life.zoom, 1.0)
        panel.on_event_capture(_mouse_down(life.display_rect.center), app)
        self.assertEqual(probe.presses, 1)

    def test_press_on_scaled_window_titlebar_focuses_without_dragging(self):
        app, panel, windows = _build()
        life = windows["life"]
        self.assertLess(life.zoom, 1.0)
        titlebar = life.display_rect
        event = _mouse_down((titlebar.left + 4, titlebar.top + 2))

        consumed = panel.on_event_capture(event, app)

        self.assertTrue(consumed)
        self.assertIs(app.window_tiling.focused_window, life)
        self.assertIsNone(panel._drag_window)

    def test_press_on_full_scale_window_body_passes_through_without_relayout(self):
        app, panel, windows = _build()
        systems = windows["systems"]
        probe = _attach_probe(systems)
        self.assertEqual(systems.zoom, 1.0)
        before = _layout_state(windows)

        event = _mouse_down(systems.display_rect.center)
        panel.on_event_capture(event, app)

        self.assertEqual(probe.presses, 1, "a full-size window receives the content press")
        self.assertIsNone(panel._drag_window)
        self.assertIs(app.window_tiling.focused_window, systems)
        self.assertEqual(_layout_state(windows), before, "no re-tile may run")

    def test_press_on_full_scale_window_titlebar_starts_normal_drag(self):
        app, panel, windows = _build()
        systems = windows["systems"]
        self.assertEqual(systems.zoom, 1.0)
        before = _layout_state(windows)
        titlebar = systems.display_rect
        event = _mouse_down((titlebar.left + 4, titlebar.top + 2))

        consumed = panel.on_event_capture(event, app)

        self.assertTrue(consumed)
        self.assertIs(panel._drag_window, systems, "titlebar press must start a drag")
        self.assertIs(app.window_tiling.focused_window, systems)
        self.assertEqual(_layout_state(windows), before, "no re-tile may run")
        panel.end_window_drag(app, release_pos=event.pos)


if __name__ == "__main__":
    unittest.main()
