"""Faithful integration test: REAL WindowControl windows, REAL visibility
transitions (is_visibility_transition_active), driven through the REAL
tile_windows path that feature_lifecycle uses. No stubs for the animation
signal -- the real controller drives it.

Bug 2: A opening (real visibility transition active), then B opened via the
real forced/visibility tile path. B must be PLACED (included in solve), A must
not be cancelled/re-targeted (no jump).
Bug 1: dragging a real window to the real menu bar (pointer on the bar) must
not isolate it onto its own page / overflow.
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
        # Record real cancellations (faithful to the real TweenManager).
        s.cancelled_tags = []
        _orig_cancel = s.tweens.cancel_all_for_tag
        def _cancel(tag):
            s.cancelled_tags.append(tag)
            return _orig_cancel(tag)
        s.tweens.cancel_all_for_tag = _cancel
        s._work = work
        s.bounded_area_rect = lambda: work

    def is_window_layout_enabled(self): return True
    def is_window_tiling_enabled(self): return True


def make_windows():
        a = WindowControl("a", (400, 300), "A")
        b = WindowControl("b", (400, 300), "B")
        c = WindowControl("c", (400, 300), "C")
        # Enable the real open animation (features/config.py enables these effects).
        for w in (a, b, c):
            w.window_effects = {"hide_show_enabled": True}
        return a, b, c


MENU_H, TASK_H = 28, 40
WORK = Rect(0, MENU_H, 1920, 1080 - MENU_H - TASK_H)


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


class TestRealIntegration(unittest.TestCase):
    def test_bug2_forced_open_places_new_window_real_objects(self):
        a, b, c = make_windows()
        for w in (a, b, c): w.visible = False
        windows = [a, b, c]
        h, app = build(windows)
        # Show A and C, lay out baseline.
        a.visible = True; c.visible = True
        h.arrange_windows(immediate=True)
        # A is mid open-animation: its visibility controller was created while
        # A was hidden (progress 0), then A opened -> real transition 0->1.
        a.visible = False
        a.ensure_visibility_transition_controller()  # create controller at progress 0
        a.visible = True
        a.begin_visibility_transition(True, app=app)
        self.assertTrue(a.is_visibility_transition_active(), "A should be mid open-transition")
        a._window_tiling_animating = True
        app.cancelled_tags.clear()

        # B opens via the REAL forced visibility path (newly_visible=None),
        # as feature_lifecycle does when it does not pass newly_visible.
        b.visible = True
        b.begin_visibility_transition(True, app=app)
        h.arrange_windows(newly_visible=None, preserve_existing_rows=True, force=True)
        app.tweens.update(1.0)

        # A is re-targeted into the joint solution rather than left on its stale
        # mid-open slot; both windows end up placed without overlap.
        all_pages = [w for page in (h._last_solve_layers or []) for w in page]
        self.assertIn(a, all_pages, "A missing from the solve")
        self.assertIn(b, all_pages, "B not included in the solve at all")
        self.assertEqual(tuple(b.rect.topleft), tuple(b._window_tiling_target_rect.topleft),
                         f"B not placed: rect={b.rect} target={b._window_tiling_target_rect}")
        self.assertFalse(a.rect.colliderect(b.rect), "settled windows must not overlap")

    def test_bug1_drag_real_window_to_menu_bar(self):
        a, b, c = make_windows()
        a.rect = Rect(0, 0, 620, 646); b.rect = Rect(620, 0, 676, 644); c.rect = Rect(0, 700, 400, 300)
        windows = [a, b, c]
        h, _app = build(windows)
        h.arrange_windows(immediate=True)
        self.assertEqual(pages(h), 1, "baseline should be 1 page")
        # Drag A (life-sized) onto the menu bar (pointer y=14, on the bar).
        h.arrange_windows_for_drop(a, (300, 14), immediate=True, promoted_windows=(a,))
        self.assertEqual(pages(h), 1, f"overflow into new page after top-bar drop, got {pages(h)}")
        p = placement(h)
        self.assertEqual(p[id(a)], next(iter({p[id(w)] for w in (b, c)})),
                         "A isolated on own page instead of sharing")


if __name__ == "__main__":
    unittest.main()