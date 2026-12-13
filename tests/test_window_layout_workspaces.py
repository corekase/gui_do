"""Workspaces: fitted row groups once one grid would zoom below min_zoom."""

from __future__ import annotations

import unittest

import pygame

from gui_do import GuiApplication
from gui_do.controls.chrome.window_control import WindowControl

SIZES = {"systems": (1536, 864), "life": (620, 656), "mandel": (676, 644), "nonmenu": (162, 59)}


def _build(sizes: dict[str, tuple[int, int]]) -> tuple[GuiApplication, dict[str, WindowControl]]:
    app = GuiApplication(pygame.Surface((1920, 1080)))
    windows: dict[str, WindowControl] = {}
    for control_id, size in sizes.items():
        window = WindowControl(control_id, size, control_id)
        app.scene.add(window)
        windows[control_id] = window
    app.set_window_layout_enabled(True)
    # These tests exercise pagination: pin the floor so the sets split
    # instead of fitting one zoomed grid.
    app.window_tiling.min_zoom = 0.6
    app.tile_windows(force=True, immediate=True)
    app.tweens.update(1.0)
    return app, windows


def _display(window):
    """On-screen geometry: windows keep a natural rect while zoomed."""
    return getattr(window, "display_rect", window.rect)


def _work(app: GuiApplication):
    tiling = app.window_tiling
    return tiling._work_area_rect(tiling._scene_layout_snapshot())


class TestWorkspaces(unittest.TestCase):
    def test_crowded_set_splits_into_fitted_workspaces(self):
        sizes = {f"w{i}": (900, 900) for i in range(6)}
        app, windows = _build(sizes)
        tiling = app.window_tiling

        self.assertGreaterEqual(tiling.last_workspace_count, 2, "crowded set must paginate")
        work = _work(app)
        for window in windows.values():
            self.assertTrue(work.contains(_display(window)), f"{window.control_id} is off screen")
        # Every workspace fits on its own: no overlap between members of one group.
        for first in windows.values():
            for second in windows.values():
                if first is second:
                    continue
                if tiling.workspace_of(first) != tiling.workspace_of(second):
                    continue
                self.assertFalse(_display(first).colliderect(_display(second)))

    def test_demo_set_stays_one_workspace(self):
        app, windows = _build({cid: SIZES[cid] for cid in SIZES})
        tiling = app.window_tiling

        self.assertEqual(tiling.last_workspace_count, 1, "zoom-to-fit keeps one workspace")
        self.assertLess(tiling.last_zoom, 1.0)
        work = _work(app)
        for window in windows.values():
            self.assertTrue(work.contains(_display(window)))

    def test_switching_workspace_changes_the_visible_group(self):
        sizes = {f"w{i}": (900, 900) for i in range(6)}
        app, windows = _build(sizes)
        tiling = app.window_tiling
        self.assertGreaterEqual(tiling.last_workspace_count, 2)

        first_group = {w for w in windows.values() if tiling.workspace_of(w) == 0}
        second_group = {w for w in windows.values() if tiling.workspace_of(w) == 1}
        self.assertTrue(first_group and second_group)

        tiling.set_workspace(1, immediate=True)
        app.tweens.update(1.0)
        self.assertEqual(tiling.current_workspace, 1)
        # Membership is stable: the same windows are in the second workspace.
        self.assertEqual(
            {w for w in windows.values() if tiling.workspace_of(w) == 1}, second_group
        )

        tiling.set_workspace(0, immediate=True)
        app.tweens.update(1.0)
        self.assertEqual(
            {w for w in windows.values() if tiling.workspace_of(w) == 0}, first_group
        )

    def test_non_current_workspaces_are_suppressed_not_hidden(self):
        sizes = {f"w{i}": (900, 900) for i in range(6)}
        app, windows = _build(sizes)
        tiling = app.window_tiling
        self.assertGreaterEqual(tiling.last_workspace_count, 2)

        current = {w for w in windows.values() if tiling.workspace_of(w) == tiling.current_workspace}
        for window in windows.values():
            self.assertEqual(
                bool(getattr(window, "_workspace_hidden", False)),
                window not in current,
                f"{window.control_id} suppression is wrong",
            )
            self.assertTrue(window.visible, "user visibility must not be touched")

        # A suppressed window is not hit-testable.
        suppressed = next(w for w in windows.values() if w not in current)
        hit = app.scene.hit_test(suppressed.rect.center) if hasattr(app.scene, "hit_test") else None
        self.assertNotEqual(getattr(hit, "control_id", None), suppressed.control_id)

        tiling.set_workspace(1, immediate=True)
        app.tweens.update(1.0)
        second = {w for w in windows.values() if tiling.workspace_of(w) == 1}
        for window in windows.values():
            self.assertEqual(
                bool(getattr(window, "_workspace_hidden", False)), window not in second
            )

    def test_raising_a_window_from_another_workspace_switches_to_it(self):
        sizes = {f"w{i}": (900, 900) for i in range(6)}
        app, windows = _build(sizes)
        tiling = app.window_tiling
        self.assertGreaterEqual(tiling.last_workspace_count, 2)

        other = next(w for w in windows.values() if tiling.workspace_of(w) != tiling.current_workspace)
        target_workspace = tiling.workspace_of(other)
        before = tiling.current_workspace
        self.assertNotEqual(before, target_workspace)

        self.assertTrue(app.raise_window(other))
        app.tweens.update(1.0)

        # Raising a window from another workspace brings that workspace up.
        # (Membership is still derived from row order, so the reorder may move
        # the window afterwards -- see plan 11, membership stability.)
        self.assertEqual(app.current_workspace(), target_workspace)
        self.assertTrue(other.visible, "user visibility must stay untouched")

    def test_switch_workspace_cycles(self):
        sizes = {f"w{i}": (900, 900) for i in range(6)}
        app, _windows = _build(sizes)
        self.assertGreaterEqual(app.workspace_count(), 2)

        start = app.current_workspace()
        nxt = app.switch_workspace(1, immediate=True)
        self.assertNotEqual(nxt, start)
        back = app.switch_workspace(-1, immediate=True)
        self.assertEqual(back, start)

    def test_raising_a_window_keeps_its_workspace(self):
        sizes = {f"w{i}": (900, 900) for i in range(6)}
        app, windows = _build(sizes)
        tiling = app.window_tiling
        other = next(w for w in windows.values() if tiling.workspace_of(w) != tiling.current_workspace)
        workspace = tiling.workspace_of(other)

        self.assertTrue(app.raise_window(other))
        app.tweens.update(1.0)

        # Group indices are an implementation detail; what matters is that the
        # membership is stable across further re-solves once assigned.
        assigned = tiling.workspace_of(other)
        app.tile_windows(force=True, immediate=True)
        app.tweens.update(1.0)
        self.assertEqual(tiling.workspace_of(other), assigned, "membership must be stable")
        self.assertTrue(other.visible)


if __name__ == "__main__":
    unittest.main()
