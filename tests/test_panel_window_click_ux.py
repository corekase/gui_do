"""Window click navigation: controls win, otherwise a scaled window grows.

* A press on a scaled-down window is offered to its content controls first.
  If a control consumes it, the control's release-based click is held for the
  double-click interval. A second click within 400 ms and 8 px cancels that
  pending control action and focuses/grows the window instead.
* If no control consumes the press, it is consumed as navigation input: the
  window is focused and grows to 100%.
* A press on a full-scale (focused) window keeps normal behaviour: titlebar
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
    """Content child that records presses and optionally consumes them."""

    def __init__(self, window: WindowControl, *, consume: bool = True) -> None:
        super().__init__(f"{window.control_id}__probe", Rect(window.rect))
        self.consume = bool(consume)
        self.presses = 0
        self.releases = 0

    def handle_event(self, _event: GuiEvent, _app, theme=None) -> bool:
        if _event.is_mouse_down(1):
            self.presses += 1
            return self.consume
        if _event.is_mouse_up(1):
            self.releases += 1
            return self.consume
        return False


class _TaskBarPresentation:
    """Task bar standing for a window list; toggles are recorded."""

    def __init__(self, windows, registered=None) -> None:
        self._windows = list(windows)
        self._registered = list(windows if registered is None else registered)
        self.toggles: list[tuple[WindowControl, bool]] = []

    def has_window(self, window) -> bool:
        return any(window is candidate for candidate in self._registered)

    def has_task_bar_entry(self, window) -> bool:
        return any(window is candidate for candidate in self._windows)

    def handle_window_toggle(self, window, next_visible) -> bool:
        if not self.has_task_bar_entry(window):
            return False
        self.toggles.append((window, bool(next_visible)))
        window.visible = bool(next_visible)
        return True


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


def _middle_down(pos: tuple[int, int]) -> GuiEvent:
    return GuiEvent(
        kind=EventType.MOUSE_BUTTON_DOWN,
        type=pygame.MOUSEBUTTONDOWN,
        pos=(int(pos[0]), int(pos[1])),
        raw_pos=(int(pos[0]), int(pos[1])),
        button=2,
    )


def _middle_up(pos: tuple[int, int]) -> GuiEvent:
    return GuiEvent(
        kind=EventType.MOUSE_BUTTON_UP,
        type=pygame.MOUSEBUTTONUP,
        pos=(int(pos[0]), int(pos[1])),
        raw_pos=(int(pos[0]), int(pos[1])),
        button=2,
    )


def _right_down(pos: tuple[int, int]) -> GuiEvent:
    return GuiEvent(
        kind=EventType.MOUSE_BUTTON_DOWN,
        type=pygame.MOUSEBUTTONDOWN,
        pos=(int(pos[0]), int(pos[1])),
        raw_pos=(int(pos[0]), int(pos[1])),
        button=3,
    )


def _right_up(pos: tuple[int, int]) -> GuiEvent:
    return GuiEvent(
        kind=EventType.MOUSE_BUTTON_UP,
        type=pygame.MOUSEBUTTONUP,
        pos=(int(pos[0]), int(pos[1])),
        raw_pos=(int(pos[0]), int(pos[1])),
        button=3,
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


def _attach_probe(window: WindowControl, *, consume: bool = True) -> _Probe:
    probe = _Probe(window, consume=consume)
    window.add(probe)
    return probe


def _layout_state(windows: dict[str, WindowControl]) -> dict[str, tuple[tuple[int, ...], float]]:
    return {
        control_id: (tuple(window.rect), round(float(window.zoom), 6))
        for control_id, window in windows.items()
    }


class TestWindowClickNavigation(unittest.TestCase):
    def test_press_on_scaled_window_body_consumes_without_scaling(self):
        app, panel, windows = _build()
        life = windows["life"]
        probe = _attach_probe(life, consume=False)
        original_focus = app.window_tiling.focused_window
        self.assertLess(life.zoom, 1.0, "life starts as a shrunken peer")

        event = _mouse_down(life.display_rect.center)
        consumed = panel.on_event_capture(event, app)

        self.assertTrue(consumed)
        self.assertTrue(event.default_prevented)
        self.assertTrue(event.propagation_stopped)
        self.assertIs(app.window_tiling.focused_window, original_focus)
        self.assertIsNone(panel._drag_window, "a pass-through press must not start a drag")
        self.assertEqual(probe.presses, 1, "the press is offered to the contents first")

        app.tweens.update(1.0)
        self.assertLess(life.zoom, 1.0, "single click must not scale the window up")
        self.assertTrue(life.active, "any left-click on the window focuses it")

    def test_press_on_scaled_window_control_operates_without_growing(self):
        app, panel, windows = _build()
        life = windows["life"]
        probe = _attach_probe(life, consume=True)
        original_focus = app.window_tiling.focused_window
        self.assertLess(life.zoom, 1.0)

        event = _mouse_down(life.display_rect.center)
        consumed = panel.on_event_capture(event, app)
        app.tweens.update(1.0)

        self.assertTrue(consumed)
        self.assertEqual(probe.presses, 1, "the control consumes and operates the press")
        self.assertIs(app.window_tiling.focused_window, original_focus)
        self.assertLess(life.zoom, 1.0, "a control click must not grow the window")
        self.assertTrue(life.active, "the clicked window still becomes active")

    def test_real_button_click_on_scaled_window_operates_without_growing(self):
        app, panel, windows = _build()
        life = windows["life"]
        clicks: list[str] = []
        button = ButtonControl(
            "scaled_cta",
            Rect(
                life.rect.x + 10,
                life.rect.y + 10,
                life.rect.width - 20,
                life.rect.height - 40,
            ),
            "Run",
            on_click=lambda: clicks.append("run"),
        )
        life.add(button)
        original_focus = app.window_tiling.focused_window
        point = life.display_rect.center

        self.assertTrue(panel.on_event_capture(_mouse_down(point), app))
        self.assertTrue(button.pressed, "the button receives the press")
        self.assertTrue(panel.on_event_capture(_mouse_up(point), app))
        self.assertEqual(clicks, [], "the single click is held for the double-click window")
        panel.update(panel.SCALED_WINDOW_DOUBLE_CLICK_INTERVAL_S + 0.05)
        app.tweens.update(1.0)

        self.assertEqual(clicks, ["run"])
        self.assertIs(app.window_tiling.focused_window, original_focus)
        self.assertLess(life.zoom, 1.0)

    def test_double_click_on_scaled_window_snaps_to_top_and_cancels_control_click(self):
        app, panel, windows = _build()
        life = windows["life"]
        clicks: list[str] = []
        button = ButtonControl(
            "scaled_cta",
            Rect(
                life.rect.x + 10,
                life.rect.y + 10,
                life.rect.width - 20,
                life.rect.height - 40,
            ),
            "Run",
            on_click=lambda: clicks.append("run"),
        )
        life.add(button)
        point = life.display_rect.center

        self.assertTrue(panel.on_event_capture(_mouse_down(point), app))
        self.assertTrue(panel.on_event_capture(_mouse_up(point), app))
        panel.update(0.05)
        self.assertTrue(panel.on_event_capture(_mouse_down(point), app))
        self.assertTrue(panel.on_event_capture(_mouse_up(point), app))
        app.tweens.update(1.0)

        self.assertEqual(clicks, [], "the double-click must not operate the control")
        self.assertFalse(button.pressed)
        self.assertIs(app.window_tiling.focused_window, life)
        self.assertEqual(life.zoom, 1.0)
        first_row = [
            window
            for window in windows.values()
            if window.visible and window.display_rect.top == life.display_rect.top
        ]
        self.assertEqual([life], first_row, "the snapped window owns the first row")

        # The double-click must produce the same layout as the top-snap action.
        ref_app, _ref_panel, ref_windows = _build()
        ref_life = ref_windows["life"]
        self.assertTrue(ref_app.snap_window_to_top_center(ref_life))
        ref_app.tweens.update(1.0)
        for control_id, window in windows.items():
            reference = ref_windows[control_id]
            self.assertEqual(tuple(window.display_rect), tuple(reference.display_rect), control_id)
            self.assertAlmostEqual(window.zoom, reference.zoom, places=6)

    def test_double_click_on_titlebar_snaps_to_top(self):
        app, panel, windows = _build()
        life = windows["life"]
        self.assertLess(life.zoom, 1.0)
        titlebar = life.display_rect
        point = (titlebar.left + 4, titlebar.top + 2)

        self.assertTrue(panel.on_event_capture(_mouse_down(point), app))
        self.assertTrue(panel.on_event_capture(_mouse_up(point), app))
        panel.update(0.05)
        self.assertTrue(panel.on_event_capture(_mouse_down(point), app))
        self.assertTrue(panel.on_event_capture(_mouse_up(point), app))
        app.tweens.update(1.0)

        self.assertIs(app.window_tiling.focused_window, life)
        self.assertEqual(life.zoom, 1.0)
        first_row = [
            window
            for window in windows.values()
            if window.visible and window.display_rect.top == life.display_rect.top
        ]
        self.assertEqual([life], first_row, "titlebar double-click snaps to its own first row")

    def test_double_click_on_full_size_window_body_snaps_to_top(self):
        app, panel, windows = _build()
        systems = windows["systems"]
        self.assertEqual(systems.zoom, 1.0)
        point = systems.display_rect.center

        self.assertTrue(panel.on_event_capture(_mouse_down(point), app))
        self.assertTrue(panel.on_event_capture(_mouse_up(point), app))
        panel.update(0.05)
        self.assertTrue(panel.on_event_capture(_mouse_down(point), app))
        self.assertTrue(panel.on_event_capture(_mouse_up(point), app))
        app.tweens.update(1.0)

        self.assertIs(app.window_tiling.focused_window, systems)
        self.assertEqual(systems.zoom, 1.0)
        first_row = [
            window
            for window in windows.values()
            if window.visible and window.display_rect.top == systems.display_rect.top
        ]
        self.assertEqual([systems], first_row, "full-size body double-click snaps to top")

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
        probe = _attach_probe(life, consume=False)
        original_focus = app.window_tiling.focused_window
        self.assertLess(life.zoom, 1.0)
        point = life.display_rect.center

        self.assertTrue(panel.on_event_capture(_mouse_down(point), app))
        self.assertTrue(panel.on_event_capture(_mouse_up(point), app))
        self.assertEqual(probe.presses, 1)
        self.assertEqual(probe.releases, 0, "no orphan release may reach the window")

        # The swallowed gesture does not poison or scale the window; the next
        # press is still recognized as the second click of a double-click and
        # runs the top-snap action instead of reaching the content again.
        app.tweens.update(1.0)
        self.assertLess(life.zoom, 1.0)
        self.assertIs(app.window_tiling.focused_window, original_focus)
        self.assertTrue(life.active, "the swallowed press still focuses the window")
        panel.on_event_capture(_mouse_down(life.display_rect.center), app)
        app.tweens.update(1.0)
        self.assertEqual(probe.presses, 1)
        self.assertIs(app.window_tiling.focused_window, life)

    def test_press_on_scaled_window_titlebar_starts_drag(self):
        app, panel, windows = _build()
        life = windows["life"]
        original_focus = app.window_tiling.focused_window
        self.assertLess(life.zoom, 1.0)
        titlebar = life.display_rect
        event = _mouse_down((titlebar.left + 4, titlebar.top + 2))

        consumed = panel.on_event_capture(event, app)

        self.assertTrue(consumed)
        self.assertIs(panel._drag_window, life, "a scaled window must be draggable")
        self.assertIs(app.window_tiling.focused_window, original_focus)
        self.assertLess(life.zoom, 1.0)

    def test_titlebar_click_without_movement_does_not_reorder(self):
        app, panel, windows = _build()
        life = windows["life"]
        self.assertLess(life.zoom, 1.0)
        before_layout = _layout_state(windows)
        before_order = [id(window) for window in panel.children]
        titlebar = life.display_rect
        point = (titlebar.left + 4, titlebar.top + 2)

        self.assertTrue(panel.on_event_capture(_mouse_down(point), app))
        self.assertTrue(panel.on_event_capture(_mouse_up(point), app))

        self.assertEqual(before_layout, _layout_state(windows))
        self.assertEqual(before_order, [id(window) for window in panel.children])
        self.assertLess(life.zoom, 1.0)
        self.assertTrue(life.active, "a titlebar click focuses the window")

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

    def test_right_click_closes_non_focused_task_bar_window_body(self):
        app, panel, windows = _build()
        life = windows["life"]
        presentation = _TaskBarPresentation([life])
        setattr(app, "window_presentation", presentation)
        probe = _attach_probe(life)
        self.assertFalse(life.active)
        point = life.display_rect.center

        self.assertTrue(panel.on_event_capture(_right_down(point), app))
        self.assertFalse(life.visible)
        self.assertEqual(presentation.toggles, [(life, False)])
        self.assertEqual(probe.presses, 0)

        self.assertTrue(panel.on_event_capture(_right_up(point), app))
        self.assertEqual(probe.releases, 0)

    def test_right_click_closes_from_titlebar_too(self):
        app, panel, windows = _build()
        life = windows["life"]
        presentation = _TaskBarPresentation([life])
        setattr(app, "window_presentation", presentation)
        self.assertFalse(life.active)
        titlebar = life.display_rect
        point = (titlebar.left + 4, titlebar.top + 2)

        self.assertTrue(panel.on_event_capture(_right_down(point), app))
        self.assertFalse(life.visible)
        self.assertEqual(presentation.toggles, [(life, False)])

    def test_right_click_ignores_windows_without_a_task_bar_entry(self):
        app, panel, windows = _build()
        life = windows["life"]
        presentation = _TaskBarPresentation([windows["systems"]])
        setattr(app, "window_presentation", presentation)

        panel.on_event_capture(_right_down(life.display_rect.center), app)

        self.assertTrue(life.visible)
        self.assertEqual(presentation.toggles, [])

    def test_right_click_ignores_registered_window_without_task_bar_entry(self):
        # The demo's non-menu window is registered for lifecycle management but
        # has no task bar/menu toggle, so it must not be closable this way.
        app, panel, windows = _build()
        life = windows["life"]
        presentation = _TaskBarPresentation([], registered=[life])
        setattr(app, "window_presentation", presentation)
        self.assertTrue(presentation.has_window(life))
        self.assertFalse(presentation.has_task_bar_entry(life))

        panel.on_event_capture(_right_down(life.display_rect.center), app)

        self.assertTrue(life.visible)
        self.assertEqual(presentation.toggles, [])

    def test_right_click_ignores_the_focused_window(self):
        app, panel, windows = _build()
        systems = windows["systems"]
        presentation = _TaskBarPresentation([systems])
        setattr(app, "window_presentation", presentation)
        self.assertTrue(systems.active)

        panel.on_event_capture(_right_down(systems.display_rect.center), app)

        self.assertTrue(systems.visible)
        self.assertEqual(presentation.toggles, [])

    def test_middle_click_is_left_for_the_command_palette(self):
        app, panel, windows = _build()
        life = windows["life"]
        presentation = _TaskBarPresentation([life])
        setattr(app, "window_presentation", presentation)
        self.assertFalse(life.active)
        point = life.display_rect.center

        panel.on_event_capture(_middle_down(point), app)
        panel.on_event_capture(_middle_up(point), app)

        self.assertTrue(life.visible, "middle-click must not close a window")
        self.assertEqual(presentation.toggles, [])


if __name__ == "__main__":
    unittest.main()
