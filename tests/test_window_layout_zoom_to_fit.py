"""Zoom-to-fit: the whole visible set fits the work area at one uniform scale."""

from __future__ import annotations

import unittest

import pygame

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


def _display(window):
    """On-screen geometry: windows keep a natural rect while zoomed."""
    return getattr(window, "display_rect", window.rect)


def _work(app: GuiApplication):
    tiling = app.window_tiling
    return tiling._work_area_rect(tiling._scene_layout_snapshot())


def _assert_no_overlaps(test: unittest.TestCase, windows) -> None:
    visible = [w for w in windows if w.visible]
    for i, first in enumerate(visible):
        for second in visible[i + 1:]:
            test.assertFalse(_display(first).colliderect(_display(second)), f"{first.control_id} overlaps {second.control_id}")


class TestZoomToFit(unittest.TestCase):
    def test_all_windows_fit_the_work_area(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        work = _work(app)

        self.assertLess(app.window_tiling.last_zoom, 1.0, "the set must be zoomed to fit")
        for window in windows.values():
            self.assertTrue(work.contains(_display(window)), f"{window.control_id} is not fully on screen")
        _assert_no_overlaps(self, windows.values())
        self.assertEqual(len(app.window_tiling._last_solve_layers or []), 1)

    def test_focus_keeps_natural_size_and_peers_scale(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        scale = app.window_tiling.last_zoom
        focus = app.window_tiling.focused_window
        self.assertIsNotNone(focus)
        self.assertEqual(focus, windows["nonmenu"])
        for control_id, (natural_w, _natural_h) in SIZES.items():
            window = windows[control_id]
            expected_w = natural_w if window is focus else round(natural_w * scale)
            self.assertLessEqual(abs(int(_display(window).width) - expected_w), 1, control_id)
            # Height is the box height: natural content + chrome, scaled.
            self.assertGreater(int(window.rect.height), 0)

    def test_hiding_windows_restores_natural_sizes(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        self.assertLess(app.window_tiling.last_zoom, 1.0)

        windows["life"].visible = False
        windows["mandel"].visible = False
        app.tile_windows(force=True, immediate=True)
        app.tweens.update(1.0)

        self.assertEqual(app.window_tiling.last_zoom, 1.0, "a fitting set is not zoomed")
        self.assertEqual(int(windows["systems"].rect.width), SIZES["systems"][0])
        self.assertEqual(int(windows["nonmenu"].rect.width), SIZES["nonmenu"][0])

    def test_repeated_tiling_does_not_compound_the_shrink(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        first = {cid: tuple(w.rect) for cid, w in windows.items()}
        scale_first = app.window_tiling.last_zoom

        app.tile_windows(force=True, immediate=True)
        app.tweens.update(1.0)

        self.assertAlmostEqual(app.window_tiling.last_zoom, scale_first, places=6)
        self.assertEqual({cid: tuple(w.rect) for cid, w in windows.items()}, first)

    def test_drop_after_scaling_keeps_everything_on_screen(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        work = _work(app)
        nonmenu = windows["nonmenu"]

        point = (int(work.centerx), int(work.top) + 8)
        grab = (nonmenu.rect.width // 2, 10)
        nonmenu.rect.topleft = (point[0] - grab[0], point[1] - grab[1])
        app.window_tiling.arrange_windows_during_drag(nonmenu, point)
        app.tweens.update(1.0)
        app.window_tiling.arrange_windows_for_drop(
            nonmenu, point, immediate=True, promoted_windows=(nonmenu,)
        )
        app.tweens.update(1.0)

        for window in windows.values():
            if window.visible:
                self.assertTrue(work.contains(_display(window)), f"{window.control_id} left the screen")
        _assert_no_overlaps(self, windows.values())

    def test_drop_focuses_the_dragged_window_at_natural_size(self):
        # The drop commit used to resize the window box instead of setting the
        # zoom, leaving a shrunk rect behind a stale zoom: display geometry then
        # disagreed with hit-testing. A drop must only move the window -- and the
        # dropped window becomes the focused (full-size) one while peers keep the
        # solved peer scale.
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        work = _work(app)
        life = windows["life"]
        natural = tuple(life.rect.size)
        zoom_before = float(life.zoom)
        self.assertLess(zoom_before, 1.0, "life starts as a scaled peer")

        point = (int(work.left) + 40, int(work.top) + 200)
        life.rect.topleft = (point[0] - 40, point[1] - 10)
        app.window_tiling.arrange_windows_during_drag(life, point)
        app.tweens.update(1.0)
        app.window_tiling.arrange_windows_for_drop(
            life, point, immediate=True, promoted_windows=(life,)
        )
        app.tweens.update(1.0)

        self.assertEqual(natural, tuple(life.rect.size), "a drop must not resize the window")
        self.assertIs(app.window_tiling.focused_window, life)
        self.assertEqual(life.zoom, 1.0, "the focused window is shown at 100%")
        scale = app.window_tiling.last_zoom
        for window in app.window_tiling.visible_windows_snapshot():
            if window is life:
                continue
            self.assertAlmostEqual(window.zoom, scale, places=6)
        self.assertEqual(
            (int(life.rect.width), int(life.rect.height)),
            (life.display_rect.width, life.display_rect.height),
        )


if __name__ == "__main__":
    unittest.main()
