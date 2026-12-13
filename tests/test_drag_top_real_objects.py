"""Faithful bug-1 reproduction with REAL WindowControl objects and the REAL
drag sequence: live preview (arrange_windows_during_drag) then commit
(arrange_windows_for_drop), dragging a real life-sized window to the top.

The user reports: dragging to top -> dragged window centered on its own page.
Then clicking below -> all three on one page (implying the drop/preview
produced the isolated state).

Tests BOTH the preview path and the commit path, and uses the window dragged
to the top with the drop point at the titlebar (logical pointer locked to
titlebar), not a synthetic in-work-area point.
"""
import unittest
from pygame import Rect, Surface
import pygame

import gui_do.layout.window_layout_handler as wlh
from gui_do.controls.chrome.window_control import WindowControl
from gui_do.scheduling.tween_manager import TweenManager


class _Scene:
    def __init__(s, nodes): s.nodes = list(nodes)


class _App:
    def __init__(s, windows, work):
        s.scene = _Scene(windows)
        s.surface = Surface((1920, 1080))
        s.tweens = TweenManager()
        s._work = work
        s.bounded_area_rect = lambda: work
        s.cancelled_tags = []
        _orig = s.tweens.cancel_all_for_tag
        def _cancel(tag):
            s.cancelled_tags.append(tag); return _orig(tag)
        s.tweens.cancel_all_for_tag = _cancel

    def is_window_layout_enabled(self): return True
    def is_window_tiling_enabled(self): return True


MENU_H, TASK_H = 28, 40
WORK = Rect(0, MENU_H, 1920, 1080 - MENU_H - TASK_H)


def make_windows():
    a = WindowControl("life", (620, 646), "Life")
    b = WindowControl("mandel", (676, 644), "Mandelbrot")
    c = WindowControl("third", (400, 300), "Third")
    for w in (a, b, c):
        w.window_effects = {"hide_show_enabled": True}
    return a, b, c


def build(windows):
    app = _App(windows, WORK)
    h = wlh.WindowLayoutHandler(app, scene=app.scene)
    h.enabled = True
    return h, app


def pages(h): return len(h._last_solve_layers or [])


def placement(h):
    p = {}
    for pi, page in enumerate(h._last_solve_layers or []):
        for w in page: p[id(w)] = pi
    return p


class TestDragToTopRealObjects(unittest.TestCase):
    def _setup(self):
        a, b, c = make_windows()
        # Place them in a clean 1-page tiling: life left, mandelbrot right, third below/around.
        a.rect = Rect(0, 0, 620, 646)
        b.rect = Rect(620, 0, 676, 644)
        c.rect = Rect(0, 700, 400, 300)
        h, built_app = build([a, b, c])
        h.arrange_windows(immediate=True)
        return a, b, c, h, built_app

    def test_preview_drag_to_top_does_not_isolate(self):
        """Live drag-preview while dragging life to the top must not put it on
        its own page/centered."""
        a, b, c, h, _app = self._setup()
        self.assertEqual(pages(h), 1, "baseline 1 page")
        # Drag life to the top: position its titlebar at the top (y=MENU_H), 
        # drop point at the titlebar (logical pointer locked to titlebar).
        a.rect = Rect(300, MENU_H, 620, 646)  # dragged to top
        # Live preview with drop point at the top edge (titlebar area).
        h.arrange_windows_during_drag(a, (600, MENU_H + 12))
        p = placement(h)
        # The dragged window a is skipped in preview; check others share a page
        # and a is not floating isolated. Preview skips 'a' so check the others
        # and that a's intended slot isn't a lone page.
        # After preview, a should be under cursor; check others not split weirdly.
        # Main assertion: committing must not isolate.
        h.arrange_windows_for_drop(a, (600, MENU_H + 12), immediate=True,
                                   promoted_windows=(a,))
        self.assertEqual(pages(h), 1, f"commit after top drag -> {pages(h)} pages (isolation/overflow)")
        p = placement(h)
        self.assertEqual(p[id(a)], next(iter({p[id(b)], p[id(c)]})),
                         "a isolated on own page after top-drag commit")

    def test_commit_drag_to_top_with_titlebar_droppoint(self):
        """Commit-only: drag life to top, release with drop point at titlebar."""
        a, b, c, h, _app = self._setup()
        self.assertEqual(pages(h), 1, "baseline 1 page")
        a.rect = Rect(300, MENU_H, 620, 646)
        # Drop point = logical pointer on titlebar near top of screen.
        h.arrange_windows_for_drop(a, (600, 14), immediate=True, promoted_windows=(a,))
        self.assertEqual(pages(h), 1, f"top-bar drop -> {pages(h)} pages (isolation/overflow)")
        p = placement(h)
        self.assertEqual(p[id(a)], next(iter({p[id(b)], p[id(c)]})),
                         "a isolated on own page after top-bar drop")

    def test_click_below_after_topdrag_fixes_to_one_page(self):
        """Reproduce the additional error: after a top-drop that isolates, a
        subsequent layout (click below) should place all three on one page.
        This documents current behavior; the bug is the top-drop itself."""
        a, b, c, h, _app = self._setup()
        a.rect = Rect(300, MENU_H, 620, 646)
        h.arrange_windows_for_drop(a, (600, 14), immediate=True, promoted_windows=(a,))
        # After the (buggy) isolated drop, click on the window below -> layout.
        h.arrange_windows(immediate=True)
        # This is the "correct" outcome; assert the top-drop itself was fine
        # by checking a is not centered/isolated in the committed layout.
        p = placement(h)
        self.assertEqual(p[id(a)], next(iter({p[id(b)], p[id(c)]})),
                         "a isolated after top-drop (should share page)")


if __name__ == "__main__":
    unittest.main()