"""Automatic layout drain: close oldest focused task-bar windows until it fits."""

from __future__ import annotations

import unittest

import pygame

from gui_do import GuiApplication, WindowLayoutHandler
from gui_do.controls.chrome.window_control import WindowControl


def _build(
    entries: list[tuple[str, tuple[int, int]]],
    size: tuple[int, int] = (1920, 1080),
) -> tuple[GuiApplication, list[WindowControl], WindowLayoutHandler]:
    app = GuiApplication(pygame.Surface(size))
    windows: list[WindowControl] = []
    for control_id, window_size in entries:
        window = WindowControl(control_id, window_size, control_id)
        window.visible = True
        app.scene.add(window)
        windows.append(window)
    app.set_window_layout_enabled(True)
    tiling = app.window_tiling
    # Seed focus recency in declaration order without triggering drain.
    tiling.auto_drain_enabled = False
    for window in windows:
        tiling.arrange_windows(
            raised_windows=(window,), focused_window=window, force=True, immediate=True
        )
    return app, windows, tiling


def _set_closer(app: GuiApplication, closed: list[str], closable: set[str]) -> None:
    def close_for_drain(window) -> bool:
        if window.control_id in closable:
            window.visible = False
            closed.append(window.control_id)
            return True
        return False

    setattr(app, "close_window_for_layout_drain", close_for_drain)


def _work(app: GuiApplication) -> pygame.Rect:
    tiling = app.window_tiling
    return tiling._work_area_rect(tiling._scene_layout_snapshot())


class TestAutomaticLayoutDrain(unittest.TestCase):
    def test_oldest_focused_closable_windows_are_closed_until_it_fits(self):
        app, windows, tiling = _build(
            [
                ("nonmenu", (700, 700)),  # not in the task-bar list: skipped
                ("old1", (700, 700)),
                ("old2", (700, 700)),
                ("new1", (700, 700)),
                ("new2", (700, 700)),
                ("focus", (1500, 900)),
            ]
        )
        closed: list[str] = []
        _set_closer(app, closed, {"old1", "old2", "new1", "new2"})
        tiling.auto_drain_enabled = True

        tiling.arrange_windows(
            raised_windows=(windows[-1],), focused_window=windows[-1], force=True, immediate=True
        )
        app.tweens.update(1.0)

        self.assertEqual(["old1", "old2"], closed)
        visible = {window.control_id: window for window in windows if window.visible}
        self.assertIn("nonmenu", visible, "non-menu windows are never drained")
        self.assertIn("new1", visible)
        self.assertIn("new2", visible)
        focus = visible["focus"]
        self.assertEqual(focus.zoom, 1.0, "focused window stays at 100%")

        work = _work(app)
        for window in visible.values():
            self.assertTrue(work.contains(window.display_rect), window.control_id)
        members = list(visible.values())
        for index, first in enumerate(members):
            for second in members[index + 1:]:
                self.assertFalse(
                    first.display_rect.colliderect(second.display_rect),
                    f"{first.control_id} overlaps {second.control_id}",
                )

    def test_screen_sized_focus_drains_every_closable_peer(self):
        app, windows, tiling = _build(
            [
                ("a", (400, 300)),
                ("b", (400, 300)),
                ("c", (400, 300)),
                ("focus", (1888, 900)),
            ]
        )
        closed: list[str] = []
        _set_closer(app, closed, {"a", "b", "c"})
        tiling.auto_drain_enabled = True

        tiling.arrange_windows(
            raised_windows=(windows[-1],), focused_window=windows[-1], force=True, immediate=True
        )
        app.tweens.update(1.0)

        self.assertEqual(["a", "b", "c"], closed)
        self.assertFalse(any(window.visible for window in windows[:-1]))
        self.assertTrue(windows[-1].visible)
        self.assertEqual(windows[-1].zoom, 1.0)

    def test_drop_overflow_uses_the_same_drain_lifecycle(self):
        app, windows, tiling = _build(
            [
                ("big", (1500, 900)),
                ("nonmenu", (162, 59)),
                ("old1", (700, 700)),
                ("old2", (700, 700)),
                ("new1", (700, 700)),
                ("new2", (700, 700)),
            ]
        )
        closed: list[str] = []
        _set_closer(app, closed, {"old1", "old2", "new1", "new2"})
        tiling.auto_drain_enabled = True
        dragged = windows[0]
        work = _work(app)
        point = (int(work.centerx), int(work.top) + 1)
        grab = (dragged.rect.width // 2, 10)
        dragged.rect.topleft = (point[0] - grab[0], point[1] - grab[1])
        # Ensure the drop is not mistaken for a nudge on the window's own slot.
        setattr(
            dragged,
            "_window_tiling_target_rect",
            pygame.Rect(-9999, -9999, dragged.rect.width, dragged.rect.height),
        )
        tiling.arrange_windows_during_drag(dragged, point)
        app.tweens.update(1.0)
        tiling.arrange_windows_for_drop(
            dragged, point, immediate=True, promoted_windows=(dragged,)
        )
        app.tweens.update(1.0)

        self.assertEqual(["old1", "old2", "new1", "new2"], closed)
        self.assertIs(tiling._focus_history[-1], dragged, "drop must mark newest focus")
        self.assertIn(dragged, tiling._recently_shown)
        self.assertEqual(dragged.zoom, 1.0)
        self.assertEqual(tiling.last_workspace_count, 1)

    def test_top_edge_drop_prefers_smaller_peer_zoom_over_drain(self):
        app, windows, tiling = _build(
            [
                ("life", (620, 656)),
                ("systems", (1536, 864)),
                ("nonmenu", (162, 59)),
            ],
            size=(1600, 900),
        )
        closed: list[str] = []
        _set_closer(app, closed, {"systems"})
        by_id = {window.control_id: window for window in windows}
        # Task-bar order, then the non-menu window, then focus life again.
        for control_id in ("systems", "life", "nonmenu", "life"):
            tiling.arrange_windows(
                raised_windows=(by_id[control_id],),
                focused_window=by_id[control_id],
                force=True,
                immediate=True,
            )
        tiling.auto_drain_enabled = True
        dragged = by_id["life"]
        work = _work(app)
        point = (int(work.centerx), int(work.top) + 1)
        grab = (dragged.rect.width // 2, 10)
        dragged.rect.topleft = (point[0] - grab[0], point[1] - grab[1])
        setattr(
            dragged,
            "_window_tiling_target_rect",
            pygame.Rect(-9999, -9999, dragged.rect.width, dragged.rect.height),
        )
        tiling.arrange_windows_during_drag(dragged, point)
        app.tweens.update(1.0)
        tiling.arrange_windows_for_drop(
            dragged, point, immediate=True, promoted_windows=(dragged,)
        )
        app.tweens.update(1.0)

        self.assertEqual([], closed, "shrink peers before closing them")
        self.assertTrue(all(window.visible for window in windows))
        self.assertIs(tiling.focused_window, dragged)
        self.assertLess(
            by_id["systems"].zoom,
            tiling.min_zoom,
            "the edge-drop floor should shrink below the normal tiling minimum",
        )
        self.assertGreaterEqual(by_id["systems"].zoom, tiling.drop_min_zoom)

    def test_interior_drop_does_not_drain_scaled_peers(self):
        app, windows, tiling = _build(
            [
                ("big", (1500, 900)),
                ("nonmenu", (162, 59)),
                ("old1", (700, 700)),
                ("old2", (700, 700)),
                ("new1", (700, 700)),
            ]
        )
        closed: list[str] = []
        _set_closer(app, closed, {"old1", "old2", "new1"})
        tiling.auto_drain_enabled = True
        dragged = windows[0]
        point = windows[2].display_rect.center
        grab = (dragged.rect.width // 2, 10)
        dragged.rect.topleft = (point[0] - grab[0], point[1] - grab[1])
        setattr(
            dragged,
            "_window_tiling_target_rect",
            pygame.Rect(-9999, -9999, dragged.rect.width, dragged.rect.height),
        )
        tiling.arrange_windows_during_drag(dragged, point)
        app.tweens.update(1.0)
        tiling.arrange_windows_for_drop(
            dragged, point, immediate=True, promoted_windows=(dragged,)
        )
        app.tweens.update(1.0)

        self.assertEqual([], closed, "an interior drop must not close peers")
        self.assertTrue(all(window.visible for window in windows))
        self.assertEqual(dragged.zoom, 1.0)

    def test_no_drain_when_the_focused_layout_already_fits(self):
        app, windows, tiling = _build(
            [
                ("a", (300, 200)),
                ("b", (400, 300)),
            ]
        )
        closed: list[str] = []
        _set_closer(app, closed, {"a", "b"})
        tiling.auto_drain_enabled = True

        tiling.arrange_windows(
            raised_windows=(windows[-1],), focused_window=windows[-1], force=True, immediate=True
        )

        self.assertEqual([], closed)
        self.assertTrue(all(window.visible for window in windows))

    def test_drain_disabled_keeps_every_window_open(self):
        app, windows, tiling = _build(
            [
                ("a", (700, 700)),
                ("b", (700, 700)),
                ("focus", (1500, 900)),
            ]
        )
        closed: list[str] = []
        _set_closer(app, closed, {"a", "b"})
        tiling.auto_drain_enabled = False

        tiling.arrange_windows(
            raised_windows=(windows[-1],), focused_window=windows[-1], force=True, immediate=True
        )

        self.assertEqual([], closed)
        self.assertTrue(all(window.visible for window in windows))


if __name__ == "__main__":
    unittest.main()
