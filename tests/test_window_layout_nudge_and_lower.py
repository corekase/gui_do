"""Regression: a nudge must not re-tile; an explicit lower must re-tile.

Two reported behaviours of the tiled desktop:

1. A window that floats alone in front of a huge window (the "systems" backdrop)
   must stay centred when the user drags it a little and releases: dropping on
   the window's own slot is a no-op, not a re-insertion into a peer row.
2. The titlebar "lower" control must actually re-flow the layout (the window
   goes to the back slot and the other windows re-tile), not only change
   z-order.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do import GuiApplication
from gui_do.controls.chrome.window_control import WindowControl

SIZES = {
    "systems": (1536, 864),
    "life": (620, 656),
    "mandel": (676, 644),
    "nonmenu": (162, 59),
}


def _build(*ids: str) -> tuple[GuiApplication, dict[str, WindowControl]]:
    app = GuiApplication(pygame.Surface((1920, 1080)))
    windows: dict[str, WindowControl] = {}
    for control_id in ids:
        window = WindowControl(control_id, SIZES[control_id], control_id)
        app.scene.add(window)
        windows[control_id] = window
    app.set_window_layout_enabled(True)
    app.tile_windows(force=True, immediate=True)
    app.tweens.update(1.0)
    return app, windows


def _pages(app: GuiApplication) -> list[list[str]]:
    return [
        [str(window.control_id) for window in page]
        for page in (app.window_tiling._last_solve_layers or [])
    ]


class TestNudgeIsNoOp(unittest.TestCase):
    def test_nudging_a_floating_window_keeps_it_centred(self):
        app, windows = _build("nonmenu", "mandel", "systems", "life")
        life = windows["life"]
        work = app.window_tiling._work_area_rect(app.window_tiling._scene_layout_snapshot())

        # Precondition: life floats alone on its page, centred over systems.
        self.assertEqual(_pages(app), [["nonmenu", "mandel"], ["systems"], ["life"]])
        before = Rect(life.rect)
        self.assertEqual(life.rect.centerx, work.centerx)

        # The user grabs the titlebar and moves it a little, then releases.
        point = (int(life.rect.centerx) + 16, int(life.rect.centery) + 8)
        app.window_tiling.arrange_windows_during_drag(life, point)
        app.tweens.update(1.0)
        app.window_tiling.arrange_windows_for_drop(
            life, point, immediate=True, promoted_windows=(life,)
        )
        app.tweens.update(1.0)

        self.assertEqual(life.rect, before, "a nudge must not move the floating window")
        self.assertEqual(_pages(app), [["nonmenu", "mandel"], ["systems"], ["life"]])

    def test_dragging_a_floating_window_far_keeps_it_centred(self):
        app, windows = _build("nonmenu", "mandel", "systems", "life")
        life = windows["life"]
        work = app.window_tiling._work_area_rect(app.window_tiling._scene_layout_snapshot())

        before = Rect(life.rect)
        self.assertEqual(_pages(app), [["nonmenu", "mandel"], ["systems"], ["life"]])
        self.assertEqual(life.rect.centerx, work.centerx)

        # Drag it well outside its own slot and release: a floating window keeps
        # its page (centred) instead of being merged into a peer row.
        point = (int(work.left) + 60, int(work.top) + 60)
        app.window_tiling.arrange_windows_during_drag(life, point)
        app.tweens.update(1.0)
        app.window_tiling.arrange_windows_for_drop(
            life, point, immediate=True, promoted_windows=(life,)
        )
        app.tweens.update(1.0)

        self.assertEqual(life.rect, before, "a floating window must stay centred")
        self.assertIn(["life"], _pages(app), "a floating window must keep its own page")


class TestLowerControlMovesToBack(unittest.TestCase):
    def test_lowering_a_row_window_reflows_its_peers(self):
        app, windows = _build("systems", "life", "mandel")
        life = windows["life"]
        mandel = windows["mandel"]

        # Precondition: life and mandel share the row in front of systems.
        self.assertEqual(_pages(app), [["systems"], ["life", "mandel"]])

        self.assertTrue(app.lower_window(life))
        app.tweens.update(1.0)

        # The lowered window owns the back page (page 0); the peers re-tile in
        # front of it, so page order and z-order stay consistent.
        self.assertEqual(_pages(app), [["life"], ["systems"], ["mandel"]])
        work = app.window_tiling._work_area_rect(app.window_tiling._scene_layout_snapshot())
        self.assertEqual(mandel.rect.centerx, work.centerx, "peer must re-centre")
        self.assertEqual(life.rect.centerx, work.centerx, "lowered window centres on its own page")
        self.assertIs(app.scene.nodes[0], life, "lower must demote z-order")

    def test_lowering_the_last_row_window_moves_its_peer(self):
        app, windows = _build("systems", "life", "mandel")
        life = windows["life"]
        mandel = windows["mandel"]

        before = Rect(life.rect)
        self.assertTrue(app.lower_window(mandel))
        app.tweens.update(1.0)

        # mandelbrot owns the back page and life re-solves (it moves and centres).
        self.assertEqual(_pages(app), [["mandel"], ["systems"], ["life"]])
        work = app.window_tiling._work_area_rect(app.window_tiling._scene_layout_snapshot())
        self.assertNotEqual(life.rect, before, "the peer must move")
        self.assertEqual(life.rect.centerx, work.centerx, "peer must re-centre")
        self.assertIs(app.scene.nodes[0], mandel, "lower must demote z-order")


if __name__ == "__main__":
    unittest.main()
