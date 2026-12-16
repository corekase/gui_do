"""Opening a window applies the top-snap focus action; startup/hide do not.

The action is applied in one place (`set_window_visible_state`), which every open path
funnels through: the task bar button, the window menu and the command palette.
"""

from __future__ import annotations

import unittest

from pygame import Rect

from gui_do.features.feature_lifecycle import set_window_visible_state


class _StubWindow:
    def __init__(self, *, visible: bool = False, transition: bool = False) -> None:
        self.control_id = "stub_window"
        self.rect = Rect(10, 20, 400, 300)
        self.visible = visible
        self.enabled = True
        self.window_effects = {"hide_show_enabled": transition, "grow_shrink_enabled": False}
        self.visibility_transition_controller = _StubTransition() if transition else None
        self.transition_started = None

    def is_window(self) -> bool:
        return True

    def ensure_visibility_transition_controller(self):
        if self.visibility_transition_controller is None:
            self.visibility_transition_controller = _StubTransition()
        return self.visibility_transition_controller

    def begin_visibility_transition(self, visible, *, app=None, binding=None) -> None:
        self.transition_started = bool(visible)

    def ensure_chrome_layout(self, theme) -> None:  # pragma: no cover - not exercised
        return None


class _StubTransition:
    def __init__(self) -> None:
        self.on_transition_complete = None

    def finish(self) -> None:
        callback = self.on_transition_complete
        self.on_transition_complete = None
        if callable(callback):
            callback()


class _StubApp:
    def __init__(self) -> None:
        self.snaps: list[str] = []

    def snap_window_to_top_center(self, window) -> bool:
        self.snaps.append(getattr(window, "control_id", ""))
        return True


class TestWindowOpenTopSnap(unittest.TestCase):
    def test_open_applies_the_top_snap(self):
        window, app = _StubWindow(visible=False), _StubApp()
        set_window_visible_state(window, True, app=app)
        self.assertTrue(window.visible)
        self.assertEqual(app.snaps, ["stub_window"])

    def test_startup_sync_does_not_snap(self):
        window, app = _StubWindow(visible=False), _StubApp()
        set_window_visible_state(window, True, app=app, focus_on_open=False)
        self.assertTrue(window.visible)
        self.assertEqual(app.snaps, [])

    def test_hiding_does_not_snap(self):
        window, app = _StubWindow(visible=True), _StubApp()
        set_window_visible_state(window, False, app=app)
        self.assertFalse(window.visible)
        self.assertEqual(app.snaps, [])

    def test_transition_open_is_pinned_before_and_after_the_transition(self):
        window, app = _StubWindow(visible=False, transition=True), _StubApp()
        set_window_visible_state(window, True, app=app)
        self.assertEqual(window.transition_started, True, "the transition did not start")
        self.assertEqual(
            app.snaps,
            ["stub_window"],
            "the layout must be solved with the window already pinned, so it grows in place",
        )
        window.visibility_transition_controller.finish()
        self.assertEqual(
            app.snaps,
            ["stub_window", "stub_window"],
            "the post-transition tile re-arranges the layout and must be re-pinned",
        )

    def test_already_visible_window_is_not_snapped_again(self):
        window, app = _StubWindow(visible=True), _StubApp()
        set_window_visible_state(window, True, app=app)
        self.assertEqual(app.snaps, [])


if __name__ == "__main__":
    unittest.main()
