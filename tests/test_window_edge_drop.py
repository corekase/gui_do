"""All four work-area edges are valid drop targets with a solved layout."""

from __future__ import annotations

import unittest

import pygame

from gui_do import GuiApplication
from gui_do.controls.chrome.window_control import WindowControl

SIZES = {
    "systems": (1536, 864),
    "life": (620, 656),
    "mandel": (676, 644),
    "other": (162, 59),
}


class TestEdgeDrops(unittest.TestCase):
    def _build(self):
        app = GuiApplication(pygame.Surface((1920, 1080)))
        windows = []
        for control_id, size in SIZES.items():
            window = WindowControl(control_id, size, control_id)
            window.visible = True
            app.scene.add(window)
            windows.append(window)
        app.set_window_layout_enabled(True)
        tiling = app.window_tiling
        tiling.arrange_windows(force=True, immediate=True)
        app.tweens.update(1.0)
        return app, windows, tiling

    def test_each_edge_drop_leaves_every_window_solved(self):
        app, windows, tiling = self._build()
        moving = next(window for window in windows if window.control_id == "life")
        work = tiling._work_area_rect(tiling._scene_layout_snapshot())
        points = {
            "top": (int(work.centerx), int(work.top) + 1),
            "bottom": (int(work.centerx), int(work.bottom) - 1),
            "left": (int(work.left) + 1, int(work.centery)),
            "right": (int(work.right) - 1, int(work.centery)),
        }
        # The row engine owns drops: an edge gesture is measured on the window's own body, and
        # only top/bottom create rows while left/right join the row at that end.
        tiling.row_engine = True
        for edge, point in points.items():
            with self.subTest(edge=edge):
                tiling.arrange_windows(force=True, immediate=True)
                app.tweens.update(1.0)
                grab = (moving.rect.width // 2, 10)
                moving.rect.topleft = (point[0] - grab[0], point[1] - grab[1])
                tiling.arrange_windows_during_drag(moving, point)
                app.tweens.update(1.0)
                tiling.arrange_windows_for_drop(
                    moving, point, immediate=True, promoted_windows=(moving,)
                )
                app.tweens.update(1.0)

                rows = [list(row) for row in (tiling._row_rows or [])]
                placed_rows = [member for row in rows for member in row]
                visible = [window for window in windows if window.visible]
                self.assertTrue(visible)
                if edge == "top":
                    self.assertGreater(
                        moving.display_rect.left,
                        work.left + 50,
                        "top drop must not be pinned into the far-left main column",
                    )
                    peer_tops = [
                        window.display_rect.top
                        for window in visible
                        if window is not moving
                    ]
                    if peer_tops:
                        self.assertLessEqual(
                            moving.display_rect.top,
                            min(peer_tops),
                            "top drop must occupy the top row",
                        )
                if edge in ("left", "right"):
                    home = next(row for row in rows if any(m is moving for m in row))
                    if edge == "left":
                        self.assertIs(home[0], moving, "a left drop joins at the row's start")
                    else:
                        self.assertIs(home[-1], moving, "a right drop joins at the row's end")
                for window in visible:
                    self.assertIn(
                        window, placed_rows, f"{edge}: {window.control_id} missing from the rows"
                    )
                    target = getattr(window, "_window_tiling_target_rect", None)
                    if not isinstance(target, pygame.Rect):
                        self.fail(f"{edge}: {window.control_id} has no target")
                    self.assertEqual(
                        tuple(window.rect.topleft),
                        tuple(target.topleft),
                        f"{edge}: {window.control_id} not placed",
                    )
                    self.assertTrue(
                        work.contains(window.display_rect),
                        f"{window.control_id} outside work area after {edge} drop",
                    )
                for index, first in enumerate(visible):
                    for second in visible[index + 1:]:
                        self.assertFalse(
                            first.display_rect.colliderect(second.display_rect),
                            f"{edge}: {first.control_id} overlaps {second.control_id}",
                        )


if __name__ == "__main__":
    unittest.main()
