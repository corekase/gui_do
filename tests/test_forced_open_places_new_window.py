"""Bug 2 (forced visibility path): when a window opens via the FORCED
visibility relayout -- tile_windows(as_visibility_event=True, force=True) with
newly_visible=None, as feature_lifecycle / panel_control do -- the newly
opening window must still be INCLUDED in the solve and PLACED, not skipped as
"mid-animation not newly shown".

Regression: before the visibility-delta fix, the skip logic treated the newly
opening window (which is also mid open-animation) as a pre-existing
mid-animation window, skipped it, and never placed it -- the layout did not
include the second opening window.
"""
import unittest
from pygame import Rect
import gui_do.layout.window_layout_handler as wlh


class _S:
    def __init__(s, r): s._rect = Rect(r)
    def get_rect(s): return Rect(s._rect)


class _Sc:
    def __init__(s, n): s.nodes = list(n)


class _W:
    def __init__(s, x, y, w, h, n=""):
        s.rect = Rect(x, y, w, h); s.visible = True; s.children = []; s.parent = None; s.name = n
    def is_window(s): return True
    def is_task_panel(s): return False
    def move_by(s, dx, dy): s.rect.move_ip(int(dx), int(dy))


class _Tween:
    def __init__(s, apply, on, tag=None): s._apply = apply; s._on = on; s._tag = tag; s.done = False
    def finish(s):
        s._apply(1.0); s.done = True
        if s._on: s._on()


class _Tweens:
    def __init__(s): s.scheduled = []; s.cancelled = []
    def tween_fn(s, d, a, **k):
        t = _Tween(a, k.get("on_complete"), k.get("tag")); s.scheduled.append(t); return t
    def cancel_all_for_tag(s, tag):
        s.cancelled.append(tag)
        s.scheduled = [tw for tw in s.scheduled if getattr(tw, "_tag", None) != tag]
    def advance(s):
        for t in list(s.scheduled):
            if not t.done: t.finish()


MENU_H, TASK_H = 28, 40
WORK_H = 1080 - MENU_H - TASK_H


class _App:
    def __init__(s, sc, work):
        s.surface = _S((0, 0, 1920, 1080)); s.scene = sc
        s.tweens = _Tweens(); s.bounded_area_rect = lambda: work


def build(windows, work):
    sc = _Sc(list(windows)); app = _App(sc, work)
    h = wlh.WindowLayoutHandler(app, scene=sc); h.enabled = True
    return h, app


class TestForcedOpenPlacesNewWindow(unittest.TestCase):
    def test_forced_open_places_new_window_mid_animation(self):
        a = _W(0, 100, 400, 300, "a")
        b = _W(500, 100, 400, 300, "b")
        c = _W(0, 600, 400, 300, "c")
        b.visible = False  # B starts hidden; it will be "opened" below.
        work = Rect(0, MENU_H, 1920, WORK_H)
        h, app = build([a, b, c], work)
        h.arrange_windows(immediate=True)  # baseline: last_visible = {a, c}

        # A mid open-animation at a live position away from its target.
        a._window_tiling_target_rect = Rect(60, 100, 400, 300)
        a.rect = Rect(20, 620, 400, 300)
        a._window_tiling_animating = True
        app.tweens.tween_fn(0.5, lambda p: None, tag=f"window_tiling:{id(a)}")
        app.tweens.scheduled.clear(); app.tweens.cancelled.clear()

        # B opens via the FORCED visibility path (newly_visible=None).
        b.visible = True
        # B just opened -> mid open-animation too. Without the visibility
        # delta it would be skipped as "mid-animation not newly shown".
        b._window_tiling_animating = True
        b.rect = Rect(700, 500, 400, 300)
        b._window_tiling_target_rect = Rect(500, 100, 400, 300)

        h.arrange_windows(newly_visible=None, preserve_existing_rows=True, force=True)
        app.tweens.advance()

        # A is re-targeted into the joint solution (a stale in-flight slot would
        # leave the layout inconsistent once both animations finish).
        self.assertNotEqual(
            tuple(a._window_tiling_target_rect.topleft),
            (60, 100),
            "A's stale mid-open target must be replaced by the joint solution",
        )

        # B (newly opening, forced path) must be included and PLACED.
        all_pages = [w for page in (h._last_solve_layers or []) for w in page]
        self.assertIn(a, all_pages, "A missing from the solve")
        self.assertIn(b, all_pages, "B not included in the solve at all")
        self.assertEqual(tuple(b.rect.topleft), tuple(b._window_tiling_target_rect.topleft),
                         "B was skipped (not placed) -- its rect != its target after anim")
        self.assertFalse(b.rect.colliderect(a._window_tiling_target_rect),
                         "B overlaps A's solved position")


if __name__ == "__main__":
    unittest.main()