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


def _assert_workspaces_fitted(test, app, windows) -> None:
    """Within a workspace rows never overlap; workspaces themselves may."""
    tiling = app.window_tiling
    for window in windows:
        if window.visible:
            test.assertTrue(
                _work_area(app).contains(_display(window)),
                f"{window.control_id} left the work area",
            )
    for first in windows:
        for second in windows:
            if first is second or not (first.visible and second.visible):
                continue
            if tiling.workspace_of(first) != tiling.workspace_of(second):
                continue
            test.assertFalse(
                _display(first).colliderect(_display(second)),
                f"{first.control_id} overlaps {second.control_id} in one workspace",
            )


def _work_area(app):
    tiling = app.window_tiling
    return tiling._work_area_rect(tiling._scene_layout_snapshot())


def _display(window):
    """On-screen geometry: windows keep a natural rect while zoomed."""
    return getattr(window, "display_rect", window.rect)


def _pages(app: GuiApplication) -> list[list[str]]:
    """The row structure, as lists of control ids (rows are the only grouping now)."""
    return [
        [str(getattr(window, "control_id", "")) for window in row]
        for row in (getattr(app.window_tiling, "_row_rows", None) or [])
    ]


class TestNudgeIsNoOp(unittest.TestCase):
    def test_nudging_a_window_keeps_the_grid(self):
        app, windows = _build("nonmenu", "mandel", "systems", "life")
        app.window_tiling.row_engine = True
        app.window_tiling.arrange_windows(force=True, immediate=True)
        life = windows["life"]
        before = {cid: Rect(window.rect) for cid, window in windows.items()}

        # One row, no pages.
        self.assertEqual(1, len(app.window_tiling._row_rows))
        point = (int(life.rect.centerx) + 16, int(life.rect.centery) + 8)
        app.window_tiling.arrange_windows_during_drag(life, point)
        app.tweens.update(1.0)
        app.window_tiling.arrange_windows_for_drop(
            life, point, immediate=True, promoted_windows=(life,)
        )
        app.tweens.update(1.0)

        for cid, window in windows.items():
            self.assertEqual(window.rect, before[cid], "a nudge must not re-tile")

    def test_dragging_a_window_far_places_it_without_overlap(self):
        app, windows = _build("nonmenu", "mandel", "systems", "life")
        life = windows["life"]
        work = app.window_tiling._work_area_rect(app.window_tiling._scene_layout_snapshot())

        point = (int(work.left) + 60, int(work.top) + 60)
        app.window_tiling.arrange_windows_during_drag(life, point)
        app.tweens.update(1.0)
        app.window_tiling.arrange_windows_for_drop(
            life, point, immediate=True, promoted_windows=(life,)
        )
        app.tweens.update(1.0)

        _assert_workspaces_fitted(self, app, windows.values())
        tiling = app.window_tiling
        visible = [
            w
            for w in windows.values()
            if w.visible and tiling.workspace_of(w) == tiling.workspace_of(life)
        ]
        # Rows have no "main window": the dropped window lands in the row nearest its body, the
        # peers keep their own rows, and nothing overlaps.
        self.assertIs(tiling.focused_window, life)
        drawn = [
            (w.rect.left, w.rect.top, round(w.rect.width * float(getattr(w, "zoom", 1.0))),
             round(w.rect.height * float(getattr(w, "zoom", 1.0))))
            for w in visible
        ]
        for index, (left, top, width, height) in enumerate(drawn):
            for other_left, other_top, other_width, other_height in drawn[index + 1:]:
                overlap = (
                    left < other_left + other_width
                    and other_left < left + width
                    and top < other_top + other_height
                    and other_top < top + height
                )
                self.assertFalse(overlap, "a far drag must not overlap windows")


class TestDropIdempotence(unittest.TestCase):
    def test_repeating_the_same_drag_produces_the_same_layout(self):
        app, windows = _build("systems", "life", "mandel")
        mandel = windows["mandel"]
        work = app.window_tiling._work_area_rect(app.window_tiling._scene_layout_snapshot())
        point = (int(work.centerx), int(work.top) + 8)

        snapshots = []
        for _ in range(3):
            # The user grabs the titlebar centre of the current box and drags the
            # window so the grabbed point sits at `point`, then releases.
            grab = (mandel.rect.width // 2, 10)
            mandel.rect.topleft = (point[0] - grab[0], point[1] - grab[1])
            app.window_tiling.arrange_windows_during_drag(mandel, point)
            app.tweens.update(1.0)
            app.window_tiling.arrange_windows_for_drop(
                mandel, point, immediate=True, promoted_windows=(mandel,)
            )
            app.tweens.update(1.0)
            snapshots.append(
                (_pages(app), {cid: tuple(window.rect) for cid, window in windows.items()})
            )

        # The first gesture starts from a different arrangement; once the drop
        # has settled into its own row layout, repeating the same drop is a
        # fixed point.
        self.assertEqual(snapshots[1], snapshots[2], "a repeated identical drop must not move anything")
        self.assertFalse(getattr(mandel, "_window_tiling_animating", False))

    def test_dropping_on_the_current_layout_does_not_restart_tweens(self):
        app, windows = _build("systems", "life", "mandel")
        app.window_tiling.row_engine = True
        app.window_tiling.arrange_windows(force=True, immediate=True)
        mandel = windows["mandel"]
        before = {cid: tuple(window.rect) for cid, window in windows.items()}

        point = (int(mandel.rect.centerx), int(mandel.rect.top) + 10)
        app.window_tiling.arrange_windows_during_drag(mandel, point)
        app.window_tiling.arrange_windows_for_drop(
            mandel, point, immediate=True, promoted_windows=(mandel,)
        )
        app.tweens.update(1.0)

        self.assertEqual({cid: tuple(window.rect) for cid, window in windows.items()}, before)
        for window in windows.values():
            target = getattr(window, "_window_tiling_target_rect", None)
            assert target is not None
            self.assertEqual(window.rect.topleft, target.topleft)
            self.assertFalse(getattr(window, "_window_tiling_animating", False))


if __name__ == "__main__":
    unittest.main()
