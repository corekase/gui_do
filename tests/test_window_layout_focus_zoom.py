"""Focused (main) window tiling: 100% focused box, peers solved to fit.

The focused window keeps its natural size; every other window is packed at the
largest scale that still fits the work area, and the size change animates with a
parallel position tween when the layout is not immediate.
"""

from __future__ import annotations

import unittest

import pygame

from gui_do import GuiApplication
from gui_do.controls.chrome.window_control import WindowControl

from tests.test_window_layout_handler_single_window_animation import (
    _RecordingTweens,
    _Tween,
    _WindowNode,
    _make_handler,
)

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
    return getattr(window, "display_rect", window.rect)


def _work(app: GuiApplication):
    tiling = app.window_tiling
    return tiling._work_area_rect(tiling._scene_layout_snapshot())


def _assert_no_overlaps(test: unittest.TestCase, windows) -> None:
    visible = [window for window in windows if window.visible]
    for index, first in enumerate(visible):
        for second in visible[index + 1:]:
            test.assertFalse(
                _display(first).colliderect(_display(second)),
                f"{first.control_id} overlaps {second.control_id}",
            )


class _TimedTweens:
    """Recording tweens that also remember each scheduled duration."""

    def __init__(self) -> None:
        self.scheduled: list[tuple[str | None, _Tween]] = []
        self.durations: list[tuple[str | None, float]] = []

    def tween_fn(self, duration, apply_fn, *, easing=None, on_complete=None, tag=None):
        self.durations.append((tag, float(duration)))
        tween = _Tween(apply_fn, on_complete)
        self.scheduled.append((tag, tween))
        return tween

    def cancel_all_for_tag(self, tag):
        self.scheduled = [(t, tw) for (t, tw) in self.scheduled if t != tag]

    def finish_all(self):
        for _tag, tween in list(self.scheduled):
            tween.finish()


class TestFocusedWindowLayout(unittest.TestCase):
    def test_focused_window_is_full_size_and_peers_scale_to_fit(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        tiling = app.window_tiling
        work = _work(app)

        focus = tiling.focused_window
        self.assertIsNotNone(focus)
        self.assertIs(focus, windows["nonmenu"], "the topmost window starts focused")
        self.assertLess(tiling.last_zoom, 1.0, "the peer set must shrink to fit")
        self.assertEqual(focus.zoom, 1.0, "the focused window is shown at 100%")
        peers = [window for window in windows.values() if window is not focus]
        for window in peers:
            self.assertAlmostEqual(window.zoom, tiling.last_zoom, places=6)

        for window in windows.values():
            self.assertTrue(
                work.contains(_display(window)), f"{window.control_id} left the work area"
            )
        _assert_no_overlaps(self, windows.values())

    def test_raising_a_peer_focuses_it_at_full_size(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        tiling = app.window_tiling
        natural = tuple(windows["life"].rect.size)
        self.assertNotEqual(tiling.focused_window, windows["life"])

        self.assertTrue(app.raise_window(windows["life"]))
        app.tweens.update(1.0)

        self.assertIs(tiling.focused_window, windows["life"])
        self.assertEqual(
            tuple(windows["life"].rect.size), natural, "focusing must not resize the box"
        )
        self.assertEqual(windows["life"].zoom, 1.0)
        for control_id, window in windows.items():
            if window is windows["life"]:
                continue
            self.assertAlmostEqual(window.zoom, tiling.last_zoom, places=6, msg=control_id)
        _assert_no_overlaps(self, windows.values())

    def test_repeated_tiling_keeps_the_focus_and_scale(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        app.raise_window(windows["life"])
        app.tweens.update(1.0)
        first = {cid: (tuple(window.rect), float(window.zoom)) for cid, window in windows.items()}
        focus = app.window_tiling.focused_window
        scale = app.window_tiling.last_zoom

        app.tile_windows(force=True, immediate=True)
        app.tweens.update(1.0)

        self.assertIs(app.window_tiling.focused_window, focus)
        self.assertAlmostEqual(app.window_tiling.last_zoom, scale, places=6)
        self.assertEqual(
            {cid: (tuple(window.rect), float(window.zoom)) for cid, window in windows.items()},
            first,
            "a plain re-tile must reproduce the focused layout",
        )

    def test_rows_are_preferred_when_both_arrangements_fit(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        life = windows["life"]
        app.raise_window(life)
        app.tweens.update(1.0)

        peers = [window for window in windows.values() if window is not life]
        self.assertTrue(
            any(peer.display_rect.left < life.display_rect.left for peer in peers),
            "row packing should place a peer on the main window's row, not all in a right column",
        )

    def test_wide_focused_window_keeps_full_width_with_peers_in_a_column(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        systems = windows["systems"]
        app.raise_window(systems)
        app.tweens.update(1.0)

        tiling = app.window_tiling
        self.assertIs(tiling.focused_window, systems)
        self.assertLess(tiling.last_zoom, 1.0)
        # The main window is untouched: full natural size, no shrink.
        self.assertEqual(systems.zoom, 1.0)
        self.assertEqual(tuple(systems.display_rect.size), tuple(systems.rect.size))

        peers = [window for window in windows.values() if window is not systems]
        main_right = systems.display_rect.right
        for peer in peers:
            self.assertGreaterEqual(
                peer.display_rect.left,
                main_right,
                f"{peer.control_id} should sit beside the main window, not below it",
            )
        tops = sorted(peer.display_rect.top for peer in peers)
        self.assertEqual(len(set(tops)), len(peers), "peers must stack vertically")
        for window in windows.values():
            self.assertTrue(_work(app).contains(_display(window)))
        _assert_no_overlaps(self, windows.values())

    def test_column_layout_does_not_restack_the_scene(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        tiling = app.window_tiling
        before = [id(window) for window in tiling._scene_snapshot().windows]

        # Focus a window without raising it: the column arrangement must not
        # rewrite the z-order (only explicit raises may restack).
        tiling.arrange_windows(focused_window=windows["systems"], force=True, immediate=True)
        app.tweens.update(1.0)

        self.assertIs(tiling.focused_window, windows["systems"])
        self.assertEqual([id(window) for window in tiling._scene_snapshot().windows], before)

    def test_visibility_relayout_keeps_the_focused_column_intact(self):
        app, windows = _build("systems", "life", "mandel", "nonmenu")
        systems = windows["systems"]
        app.raise_window(systems)
        app.tweens.update(1.0)

        windows["life"].visible = False
        app.tile_windows(as_visibility_event=True, force=True, immediate=True)
        app.tweens.update(1.0)

        tiling = app.window_tiling
        self.assertIs(tiling.focused_window, systems)
        self.assertEqual(systems.zoom, 1.0)
        for control_id in ("mandel", "nonmenu"):
            peer = windows[control_id]
            self.assertLess(peer.zoom, 1.0, control_id)
            self.assertGreaterEqual(
                peer.display_rect.left, systems.display_rect.right, control_id
            )

    def test_recently_shown_window_is_retiled_when_another_window_hides(self):
        app = GuiApplication(pygame.Surface((1920, 1080)))
        windows: dict[str, WindowControl] = {}
        for control_id, size in {
            "systems": (1536, 864),
            "life": (620, 656),
            "mandel": (676, 644),
        }.items():
            window = WindowControl(control_id, size, control_id)
            window.visible = False
            app.scene.add(window)
            windows[control_id] = window
        app.set_window_layout_enabled(True)

        def show(window: WindowControl) -> None:
            window.visible = True
            app.tile_windows(
                newly_visible=(window,),
                raised_windows=(window,),
                as_visibility_event=True,
                force=True,
                immediate=True,
            )
            app.tweens.update(1.0)

        show(windows["systems"])
        show(windows["mandel"])
        show(windows["life"])
        life = windows["life"]
        before = tuple(life.rect.topleft)

        windows["systems"].visible = False
        app.tile_windows(as_visibility_event=True, force=True, immediate=True)
        app.tweens.update(1.0)

        # The just-shown main window must join the new solve instead of being
        # pinned to the transient row it was given when it opened.
        self.assertNotEqual(tuple(life.rect.topleft), before)
        target = getattr(life, "_window_tiling_target_rect", None)
        if not isinstance(target, pygame.Rect):
            self.fail("life window has no tiling target")
        self.assertEqual(tuple(life.rect.topleft), tuple(target.topleft))
        self.assertIs(app.window_tiling.focused_window, life)

    def test_recently_shown_window_survives_an_intervening_window_show(self):
        app = GuiApplication(pygame.Surface((1920, 1080)))
        windows: dict[str, WindowControl] = {}
        for control_id, size in {
            "systems": (1536, 864),
            "life": (620, 656),
            "mandel": (676, 644),
        }.items():
            window = WindowControl(control_id, size, control_id)
            window.visible = False
            app.scene.add(window)
            windows[control_id] = window
        app.set_window_layout_enabled(True)

        def show(window: WindowControl) -> None:
            window.visible = True
            app.tile_windows(
                newly_visible=(window,),
                raised_windows=(window,),
                as_visibility_event=True,
                force=True,
                immediate=True,
            )
            app.tweens.update(1.0)

        # mandelbrot -> life -> systems -> systems: showing systems must not
        # forget that life's row is still transient.
        show(windows["mandel"])
        show(windows["life"])
        show(windows["systems"])
        life = windows["life"]
        before = tuple(life.rect.topleft)

        windows["systems"].visible = False
        app.tile_windows(as_visibility_event=True, force=True, immediate=True)
        app.tweens.update(1.0)

        self.assertNotEqual(tuple(life.rect.topleft), before)
        target = getattr(life, "_window_tiling_target_rect", None)
        if not isinstance(target, pygame.Rect):
            self.fail("life window has no tiling target")
        self.assertEqual(tuple(life.rect.topleft), tuple(target.topleft))

    def test_recently_shown_window_survives_a_drag_before_the_hide(self):
        app = GuiApplication(pygame.Surface((1920, 1080)))
        windows: dict[str, WindowControl] = {}
        for control_id, size in {
            "systems": (1536, 864),
            "life": (620, 656),
            "mandel": (676, 644),
            "other": (162, 59),
        }.items():
            window = WindowControl(control_id, size, control_id)
            window.visible = False
            app.scene.add(window)
            windows[control_id] = window
        app.set_window_layout_enabled(True)
        other = windows["other"]
        other.visible = True
        app.tile_windows(force=True, immediate=True)
        app.tweens.update(1.0)

        def show(window: WindowControl) -> None:
            window.visible = True
            app.tile_windows(
                newly_visible=(window,),
                raised_windows=(window,),
                as_visibility_event=True,
                force=True,
                immediate=True,
            )
            app.tweens.update(1.0)

        show(windows["mandel"])
        show(windows["life"])

        tiling = app.window_tiling
        work = tiling._work_area_rect(tiling._scene_snapshot())
        point = (int(work.centerx), int(work.top) + 8)
        grab = (other.rect.width // 2, 10)
        other.rect.topleft = (point[0] - grab[0], point[1] - grab[1])
        tiling.arrange_windows_during_drag(other, point)
        app.tweens.update(1.0)
        tiling.arrange_windows_for_drop(
            other, point, immediate=True, promoted_windows=(other,)
        )
        app.tweens.update(1.0)

        show(windows["systems"])
        life = windows["life"]
        before = tuple(life.rect.topleft)
        windows["systems"].visible = False
        app.tile_windows(as_visibility_event=True, force=True, immediate=True)
        app.tweens.update(1.0)

        self.assertNotEqual(tuple(life.rect.topleft), before)
        target = getattr(life, "_window_tiling_target_rect", None)
        if not isinstance(target, pygame.Rect):
            self.fail("life window has no tiling target")
        self.assertEqual(tuple(life.rect.topleft), tuple(target.topleft))

    def test_column_block_is_centered_with_a_gap_not_left_padding(self):
        app = GuiApplication(pygame.Surface((1920, 1080)))
        windows = []
        for control_id, size in {
            "life": (620, 656),
            "systems": (1536, 864),
            "mandel": (676, 644),
        }.items():
            window = WindowControl(control_id, size, control_id)
            window.visible = True
            app.scene.add(window)
            windows.append(window)
        app.set_window_layout_enabled(True)
        app.tile_windows(force=True, immediate=True)
        app.tweens.update(1.0)
        life = next(window for window in windows if window.control_id == "life")
        app.raise_window(life)
        app.tweens.update(1.0)

        tiling = app.window_tiling
        work = tiling._work_area_rect(tiling._scene_layout_snapshot())
        peers = [window for window in windows if window is not life]
        self.assertGreater(
            life.display_rect.left,
            work.left + 10,
            "the main+column block should be centered, not pinned to the padding",
        )
        nearest_gap = min(
            peer.display_rect.left - life.display_rect.right for peer in peers
        )
        self.assertLessEqual(
            nearest_gap,
            tiling.gap + 1,
            "the peer column should sit one gap from the main window",
        )

    def test_a_set_that_fits_needs_no_shrinking(self):
        app = GuiApplication(pygame.Surface((1920, 1080)))
        windows = [
            WindowControl(f"w{index}", (300, 200), f"w{index}") for index in range(2)
        ]
        for window in windows:
            app.scene.add(window)
        app.set_window_layout_enabled(True)
        app.tile_windows(force=True, immediate=True)
        app.tweens.update(1.0)

        self.assertEqual(app.window_tiling.last_zoom, 1.0)
        for window in windows:
            self.assertEqual(window.zoom, 1.0)


class TestFocusScaleAnimation(unittest.TestCase):
    def test_focus_switch_animates_size_and_position_in_parallel(self):
        a = _WindowNode(0, 0, 900, 900)
        b = _WindowNode(0, 0, 900, 900)
        c = _WindowNode(0, 0, 300, 200)
        tweens = _RecordingTweens()
        handler, _app, _scene = _make_handler([a, b, c], tweens=tweens)

        # Settle with c focused (topmost): a and b are the scaled peers.
        handler.arrange_windows(immediate=True)
        self.assertIs(handler.focused_window, c)
        peer_scale = handler.last_zoom
        self.assertLess(peer_scale, 1.0)
        tweens.scheduled.clear()
        tweens.cancelled.clear()

        # Focus a: it grows to 100% while the peers shrink to the new fit.
        handler.arrange_windows(raised_windows=(a,))
        self.assertIs(handler.focused_window, a)
        self.assertTrue(getattr(a, "_window_tiling_animating", False))

        counts: dict[int, int] = {}
        for tag, _tween in tweens.scheduled:
            for window in (a, b, c):
                if tag == f"window_tiling:{id(window)}":
                    counts[id(window)] = counts.get(id(window), 0) + 1
        for window in (a, b, c):
            self.assertGreaterEqual(
                counts.get(id(window), 0),
                2,
                "each affected window runs a size tween and a position tween",
            )

        tweens.finish_all()

        self.assertEqual(a.zoom, 1.0, "the focused window lands at 100%")
        self.assertLess(handler.last_zoom, 1.0)
        for window in (b, c):
            self.assertAlmostEqual(window.zoom, handler.last_zoom, places=6)
        self.assertFalse(getattr(a, "_window_tiling_animating", True))

        def _shown(window):
            rect = pygame.Rect(window.rect)
            zoom = float(getattr(window, "zoom", 1.0) or 1.0)
            return pygame.Rect(
                rect.x, rect.y, max(1, round(rect.width * zoom)), max(1, round(rect.height * zoom))
            )

        shown = [_shown(window) for window in (a, b, c)]
        for index, first in enumerate(shown):
            for second in shown[index + 1:]:
                self.assertFalse(first.colliderect(second), "animated slots must not overlap")

    def test_relayout_staggers_tween_completion_times(self):
        a = _WindowNode(0, 0, 900, 900)
        b = _WindowNode(0, 0, 900, 900)
        c = _WindowNode(0, 0, 300, 200)
        tweens = _TimedTweens()
        handler, _app, _scene = _make_handler([a, b, c], tweens=tweens)
        handler.arrange_windows(immediate=True)

        handler.arrange_windows(raised_windows=(a,))
        durations = [duration for _tag, duration in tweens.durations]
        self.assertTrue(durations)
        self.assertGreater(
            len(set(round(duration, 6) for duration in durations)),
            1,
            "layout tweens must not all finish on the same frame",
        )
        self.assertGreaterEqual(min(durations), 0.5)
        self.assertLessEqual(
            max(durations),
            0.5 + handler.animation_stagger_max_seconds + 1e-9,
        )

    def test_relayout_retargets_inflight_tween_with_remaining_time(self):
        a = _WindowNode(0, 0, 900, 900)
        b = _WindowNode(0, 0, 900, 900)
        c = _WindowNode(0, 0, 300, 200)
        tweens = _TimedTweens()
        handler, _app, _scene = _make_handler([a, b, c], tweens=tweens)
        now = [100.0]
        handler._clock = lambda: now[0]
        handler.animation_stagger_seconds = 0.0

        handler.arrange_windows(immediate=True)  # settle with c focused
        handler.arrange_windows(raised_windows=(a,))
        self.assertTrue(tweens.durations)
        for _tag, duration in tweens.durations:
            self.assertAlmostEqual(duration, 0.5, places=6)

        # A solve 0.2 s into the 0.5 s tween retargets with the 0.3s that remain.
        tweens.durations.clear()
        now[0] += 0.2
        handler.arrange_windows(raised_windows=(a,), force=True)
        self.assertTrue(tweens.durations)
        for _tag, duration in tweens.durations:
            self.assertAlmostEqual(duration, 0.3, places=2)

        # Once settled, the next animation gets the full duration again.
        tweens.finish_all()
        tweens.durations.clear()
        now[0] = 200.0
        handler.arrange_windows(raised_windows=(b,))
        self.assertTrue(tweens.durations)
        for _tag, duration in tweens.durations:
            self.assertAlmostEqual(duration, 0.5, places=6)


if __name__ == "__main__":
    unittest.main()
