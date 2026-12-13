"""Realistic regression: with the real menu bar (28px) and task bar (~40px)
shrinking the work area, dragging life (620x646) or mandelbrot (676x644) to
the top/bottom bar must NOT isolate that window onto its own page / overflow
into a second page -- the three windows fit on one page and should share it.

Covers both the immediate drop and the full animated drop path.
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


class _P:
    def __init__(s, c):
        s.children = list(c); [setattr(x, 'parent', s) for x in s.children]
        s.visible = True; s.rect = Rect(0, 0, 0, 0)
    def is_window(s): return False
    def is_task_panel(s): return False


class _Tween:
    def __init__(s, apply, on): s._apply = apply; s._on = on; s.done = False
    def finish(s):
        s._apply(1.0); s.done = True
        if s._on: s._on()


class _Tweens:
    def __init__(s): s.scheduled = []
    def tween_fn(s, d, a, **k):
        t = _Tween(a, k.get("on_complete")); s.scheduled.append(t); return t
    def cancel_all_for_tag(s, t): pass
    def advance(s):
        for t in list(s.scheduled):
            if not t.done: t.finish()


# Real app: 1920x1080 screen, 28px menu bar + 40px task bar -> work area 1012 tall.
MENU_H, TASK_H = 28, 40
WORK_H = 1080 - MENU_H - TASK_H
LIFE, MANDEL, THIRD = (620, 646), (676, 644), (400, 300)


class _App:
    def __init__(s, sc, work):
        s.surface = _S((0, 0, 1920, 1080)); s.scene = sc
        s.tweens = _Tweens(); s.bounded_area_rect = lambda: work


def build(windows, work):
    sc = _Sc(list(windows)); app = _App(sc, work)
    h = wlh.WindowLayoutHandler(app, scene=sc); h.enabled = True
    return h, app


def pages(h): return len(h._last_solve_layers or [])


def placement(h):
    p = {}
    for pi, page in enumerate(h._last_solve_layers or []):
        for w in page: p[id(w)] = pi
    return p


class TestDragToEdgesRealisticMenuBar(unittest.TestCase):
    def _check(self, sizes, drag_idx, pointer, label, animated):
        wins = [_W(0, 0, w, h, f"w{i}") for i, (w, h) in enumerate(sizes)]
        work = Rect(0, MENU_H, 1920, WORK_H)
        h, app = build(wins, work)
        h.arrange_windows(immediate=True)
        self.assertEqual(pages(h), 1, f"{label}: clean baseline should be 1 page (work_h={WORK_H})")
        h.arrange_windows_for_drop(wins[drag_idx], pointer, immediate=not animated,
                                   promoted_windows=(wins[drag_idx],))
        if animated:
            app.tweens.advance()
        self.assertEqual(pages(h), 1, f"{label}: overflow into new page (animated={animated}), got {pages(h)}")
        p = placement(h)
        drag_page = p[id(wins[drag_idx])]
        others = {p[id(w)] for i, w in enumerate(wins) if i != drag_idx}
        self.assertEqual(drag_page, next(iter(others)),
                         f"{label}: dragged window isolated on own page instead of sharing (animated={animated})")

    def _edge(self, i, animated):
        top = (300, MENU_H + 16)
        bottom = (300, MENU_H + WORK_H - 16)
        self._check([LIFE, MANDEL, THIRD], i, top, f"drag idx {i} top", animated)
        self._check([LIFE, MANDEL, THIRD], i, bottom, f"drag idx {i} bottom", animated)

    def test_life_immediate(self): self._edge(0, False)
    def test_mandel_immediate(self): self._edge(1, False)
    def test_life_animated(self): self._edge(0, True)
    def test_mandel_animated(self): self._edge(1, True)

    def test_on_actual_menu_bar(self):
        # Pointer physically on the menu bar (y < MENU_H), not just inside the
        # work area near the top -- the real "drag to the top bar" case.
        self._check([LIFE, MANDEL, THIRD], 0, (300, 14), "life on menu bar", False)
        self._check([LIFE, MANDEL, THIRD], 1, (300, 14), "mandel on menu bar", False)
        self._check([LIFE, MANDEL, THIRD], 0, (300, MENU_H + WORK_H + TASK_H - 14),
                    "life on task bar", False)

    def test_on_menu_bar_animated(self):
        self._check([LIFE, MANDEL, THIRD], 1, (300, 14), "mandel on menu bar anim", True)


if __name__ == "__main__":
    unittest.main()