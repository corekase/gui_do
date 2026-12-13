"""Regression: a drop must not reshuffle the user's own window stacking.

Reported: with a huge systems window raised above the windows it covers, and a
small window in front of it, dragging that small window even slightly and
releasing it used to bring the covered windows back in front of the systems
window.

The cause was z-order being re-derived from the solve's page grouping on every
relayout: the drop splices the dragged window into a reading-order packing
order, and flattening the new pages rewrote the scene order -- overriding the
stacking the user had established. Scene order is now the source of truth and a
relayout only applies explicit raise/lower (and newly-visible promotion).
"""

from __future__ import annotations

import unittest

from pygame import Rect, Surface

from gui_do.controls.chrome.window_control import WindowControl
from gui_do.layout.window_layout_handler import WindowLayoutHandler
from gui_do.scheduling.tween_manager import TweenManager


class _Scene:
    def __init__(self, nodes):
        self.nodes = list(nodes)


class _App:
    def __init__(self, scene):
        self.scene = scene
        self.surface = Surface((1920, 1080))
        self.tweens = TweenManager()
        self._work = Rect(0, 28, 1920, 1080 - 28 - 40)

    def bounded_area_rect(self):
        return Rect(self._work)

    def is_window_layout_enabled(self):
        return True

    def is_window_tiling_enabled(self):
        return True


def _build():
    behind_one = WindowControl("behind_one", (400, 300), "Behind One")
    behind_two = WindowControl("behind_two", (400, 300), "Behind Two")
    systems = WindowControl("systems", (1536, 864), "Systems")
    front = WindowControl("front", (400, 300), "Front")
    for window in (behind_one, behind_two, systems, front):
        window.rect = Rect(0, 0, window.rect.width, window.rect.height)

    scene = _Scene([behind_one, behind_two, systems, front])
    app = _App(scene)
    handler = WindowLayoutHandler(app, scene=scene)
    handler.enabled = True
    handler.arrange_windows(immediate=True)
    return handler, scene, app, behind_one, behind_two, systems, front


class TestDropKeepsStacking(unittest.TestCase):
    def _assert_systems_above_covered(self, scene, behind_one, behind_two, systems):
        self.assertLess(
            scene.nodes.index(behind_one),
            scene.nodes.index(systems),
            "covered window moved in front of the systems window",
        )
        self.assertLess(
            scene.nodes.index(behind_two),
            scene.nodes.index(systems),
            "covered window moved in front of the systems window",
        )

    def test_dragging_front_window_keeps_systems_over_covered_windows(self):
        handler, scene, app, behind_one, behind_two, systems, front = _build()

        # The systems window opened after the covered pair, and the front window
        # after that: systems covers the pair, the front window covers systems.
        self._assert_systems_above_covered(scene, behind_one, behind_two, systems)
        self.assertLess(scene.nodes.index(systems), scene.nodes.index(front))

        # Drag the front window a little and release it where it is.
        drop_point = (int(front.rect.centerx) + 24, int(front.rect.centery) + 12)
        handler.arrange_windows_during_drag(front, drop_point)
        app.tweens.update(1.0)
        handler.arrange_windows_for_drop(
            front,
            drop_point,
            immediate=True,
            promoted_windows=(front,),
        )

        # The drop may move the dragged window, but it must not restack peers.
        self._assert_systems_above_covered(scene, behind_one, behind_two, systems)
        self.assertIs(scene.nodes[-1], front)

    def test_plain_relayout_keeps_systems_above_covered_windows(self):
        handler, scene, _app, behind_one, behind_two, systems, _front = _build()

        self._assert_systems_above_covered(scene, behind_one, behind_two, systems)
        handler.arrange_windows(force=True, immediate=True)

        self._assert_systems_above_covered(scene, behind_one, behind_two, systems)

    def test_explicitly_raised_systems_window_stays_in_front(self):
        handler, scene, _app, _behind_one, _behind_two, systems, _front = _build()

        # The user clicks the systems window: it rises above everything.
        handler.arrange_windows(raised_windows=(systems,), force=True, immediate=True)
        self.assertIs(scene.nodes[-1], systems)

        # Any later relayout keeps that explicit stacking.
        handler.arrange_windows(force=True, immediate=True)
        self.assertIs(scene.nodes[-1], systems)


if __name__ == "__main__":
    unittest.main()
