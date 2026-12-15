"""Controls Demo window lifecycle tests."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from features.controls_demo.controls_demo_presenter import ControlsDemoPresenter
from features.controls_demo.controls_demo_specs import CONTROLS_DEMO_WINDOW_SPEC


class TestControlsDemoWindow(unittest.TestCase):
    def test_window_starts_hidden_until_task_bar_toggle(self):
        presenter = ControlsDemoPresenter(feature=None, host=None)
        presenter.window = SimpleNamespace(visible=True)

        presenter.on_create()

        self.assertFalse(presenter.window.visible)

    def test_window_keeps_old_systems_footprint(self):
        self.assertEqual("Controls Demo", CONTROLS_DEMO_WINDOW_SPEC.title)
        self.assertEqual((1536, 864), CONTROLS_DEMO_WINDOW_SPEC.size)


if __name__ == "__main__":
    unittest.main()
