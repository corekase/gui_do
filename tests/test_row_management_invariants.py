"""Row-management invariants: minimum one row (may be empty), maximum rows = window count.

The desktop rules pinned here:

* the layout always holds at least one row, and with an empty window set that row is empty;
* closing a window that was the sole member of its row removes that row;
* the row count never exceeds the number of windows in the work area;
* a departed window leaves no stale structure behind (the old early-return on an empty window
  set used to keep the whole previous structure alive).
"""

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


def _build():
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


def _rows(tiling):
    return [[getattr(member, "control_id", member) for member in row] for row in (tiling._row_rows or [])]


class TestRowMinimum(unittest.TestCase):
    def test_a_fresh_scene_settles_on_one_empty_row(self):
        app = GuiApplication(pygame.Surface((1920, 1080)))
        app.set_window_layout_enabled(True)
        tiling = app.window_tiling
        tiling.arrange_windows(force=True, immediate=True)
        self.assertEqual([[]], tiling._row_rows, "the minimum is one row, and it may be empty")

    def test_row_state_for_an_empty_set_returns_one_empty_row(self):
        app = GuiApplication(pygame.Surface((1920, 1080)))
        app.set_window_layout_enabled(True)
        tiling = app.window_tiling
        self.assertEqual([[]], tiling.row_state_for([]))

    def test_hiding_every_window_leaves_one_empty_row_and_no_stale_members(self):
        app, windows, tiling = _build()
        self.assertTrue(tiling._row_rows, "setup: the layout holds rows")
        for window in windows:
            window.visible = False
        app.tile_windows(as_visibility_event=True, force=True, immediate=True)
        app.tweens.update(1.0)
        self.assertEqual([[]], tiling._row_rows, "the last close settles on the empty minimum row")
        flat = [member for row in (tiling._row_rows or []) for member in row]
        self.assertEqual([], flat, "no departed window may survive in the structure")

    def test_showing_a_window_into_the_empty_row_creates_a_real_row(self):
        app, windows, tiling = _build()
        for window in windows:
            window.visible = False
        app.tile_windows(as_visibility_event=True, force=True, immediate=True)
        app.tweens.update(1.0)
        self.assertEqual([[]], tiling._row_rows)
        windows[1].visible = True
        app.tile_windows(as_visibility_event=True, force=True, immediate=True)
        app.tweens.update(1.0)
        self.assertEqual([["life"]], _rows(tiling), "the shown window owns a fresh row")


class TestRowRemoval(unittest.TestCase):
    def test_closing_a_sole_member_removes_its_row_and_only_its_row(self):
        app, windows, tiling = _build()
        work = tiling._work_area_rect(tiling._scene_snapshot())
        other = next(window for window in windows if window.control_id == "other")
        # Move 'other' into a row of its own at the bottom edge. The edge gesture is the
        # dragged window's border contact against the work area (decision D-3), gated on
        # arrival (D-4): the session starts away from the edge, then the window arrives at
        # the bottom border during the drag.
        tiling.arrange_windows_during_drag(other, (int(work.centerx), int(work.centery)))
        app.tweens.update(1.0)
        drawn_h = max(1, round(other.rect.height * other.zoom))
        other.rect.topleft = (
            int(work.centerx) - other.rect.width // 2,
            int(work.bottom) - drawn_h,
        )
        tiling.arrange_windows_during_drag(other, (int(work.centerx), int(work.bottom) - 1))
        app.tweens.update(1.0)
        tiling.arrange_windows_for_drop(
            other, (int(work.centerx), int(work.bottom) - 1), immediate=True
        )
        app.tweens.update(1.0)
        self.assertEqual(2, len(tiling._row_rows), "setup: the sole member holds its own row")
        other.visible = False
        app.tile_windows(as_visibility_event=True, force=True, immediate=True)
        app.tweens.update(1.0)
        self.assertEqual(1, len(tiling._row_rows), "the emptied row is removed")
        self.assertNotIn("other", _rows(tiling)[0], "the surviving row keeps its members")

    def test_closing_the_last_row_sole_member_leaves_the_empty_minimum(self):
        app, windows, tiling = _build()
        work = tiling._work_area_rect(tiling._scene_snapshot())
        other = next(window for window in windows if window.control_id == "other")
        tiling.arrange_windows_during_drag(other, (int(work.centerx), int(work.bottom) - 1))
        app.tweens.update(1.0)
        tiling.arrange_windows_for_drop(
            other, (int(work.centerx), int(work.bottom) - 1), immediate=True
        )
        app.tweens.update(1.0)
        # Close everything except 'other', then close 'other': the last row empties.
        for window in windows:
            if window is not other:
                window.visible = False
        app.tile_windows(as_visibility_event=True, force=True, immediate=True)
        app.tweens.update(1.0)
        other.visible = False
        app.tile_windows(as_visibility_event=True, force=True, immediate=True)
        app.tweens.update(1.0)
        self.assertEqual([[]], tiling._row_rows, "the desktop keeps its minimum empty row")


class TestRowMaximum(unittest.TestCase):
    def test_the_row_count_never_exceeds_the_window_count(self):
        app, windows, tiling = _build()
        work = tiling._work_area_rect(tiling._scene_snapshot())

        def check(label: str) -> None:
            visible = [window for window in windows if window.visible]
            rows = tiling._row_rows or []
            self.assertLessEqual(
                len(rows),
                len(visible),
                f"{label}: more rows ({len(rows)}) than windows ({len(visible)})",
            )
            for row in rows:
                self.assertTrue(row, f"{label}: a non-minimum row is empty")

        check("initial")
        # Every window to the bottom edge in turn: each drop may open a row.
        for window in windows:
            tiling.arrange_windows_during_drag(window, (int(work.centerx), int(work.bottom) - 1))
            app.tweens.update(1.0)
            tiling.arrange_windows_for_drop(
                window, (int(work.centerx), int(work.bottom) - 1), immediate=True
            )
            app.tweens.update(1.0)
            check(f"after bottom drop of {window.control_id}")
        # And joining rows back never adds rows.
        for window in windows[1:]:
            tiling.arrange_windows_during_drag(window, (int(work.centerx), int(work.centery)))
            app.tweens.update(1.0)
            tiling.arrange_windows_for_drop(
                window, (int(work.centerx), int(work.centery)), immediate=True
            )
            app.tweens.update(1.0)
            check(f"after centre drop of {window.control_id}")


if __name__ == "__main__":
    unittest.main()
