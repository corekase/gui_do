"""Repro: with 3 sizable windows (life 620x646, mandelbrot 676x644, + a small
third) that fit cleanly on ONE page, dragging a tall window (life or
mandelbrot) to the TOP or BOTTOM bar used to isolate that window onto its own
new page (floated centered over the other two) and overflow into a second page,
even though the windows fit on one page. Middle drops were fine.

Fix: when the forced edge-drop plan isolates the dragged window on its own page
while others are on other pages, but a single-page layout fits without
overlaps, prefer the single-page layout.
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
    def __init__(s, x, y, w, h, n=""): s.rect = Rect(x, y, w, h); s.visible = True; s.children = []; s.parent = None; s.name = n
    def is_window(s): return True
    def is_task_panel(s): return False
    def move_by(s, dx, dy): s.rect.move_ip(int(dx), int(dy))


class _P:
    def __init__(s, c): s.children = list(c); [setattr(x, 'parent', s) for x in s.children]; s.visible = True; s.rect = Rect(0, 0, 0, 0)
    def is_window(s): return False
    def is_task_panel(s): return False


class _T:
    def tween_fn(s, d, a, **k): a(1.0)
    def cancel_all_for_tag(s, t): pass


class _App:
    def __init__(s, sc): s.surface = _S((0, 0, 1920, 1080)); s.scene = sc; s.tweens = _T(); s.bounded_area_rect = lambda: Rect(0, 0, 1920, 1080)


def build(windows):
    sc = _Sc(list(windows))
    app = _App(sc)
    h = wlh.WindowLayoutHandler(app, scene=sc)
    h.enabled = True
    return h


def pages(h):
    return len(h._last_solve_layers or [])


def placement(h):
    p = {}
    for pi, page in enumerate(h._last_solve_layers or []):
        for w in page:
            p[id(w)] = pi
    return p


# life 620x646, mandelbrot 676x644, small third 400x300 -> clean = 1 page
LIFE, MANDEL, THIRD = (620, 646), (676, 644), (400, 300)


class TestDragToTopBottomNoOverflow(unittest.TestCase):
    def _check(self, sizes, drag_idx, pointer, label):
        wins = [_W(0, 0, w, h, f"w{i}") for i, (w, h) in enumerate(sizes)]
        h = build(wins)
        h.arrange_windows(immediate=True)
        self.assertEqual(pages(h), 1, f"{label}: clean baseline should be 1 page")
        h.arrange_windows_for_drop(wins[drag_idx], pointer, immediate=True, promoted_windows=(wins[drag_idx],))
        self.assertEqual(pages(h), 1, f"{label}: dragging to edge should not overflow into a new page, got {pages(h)}")
        p = placement(h)
        drag_page = p[id(wins[drag_idx])]
        others = {p[id(w)] for i, w in enumerate(wins) if i != drag_idx}
        self.assertEqual(drag_page, list(others)[0],
                         f"{label}: dragged window should share a page with the others, not be isolated on its own page")

    def test_drag_life_to_top(self):
        self._check([LIFE, MANDEL, THIRD], 0, (300, 16), "life top")

    def test_drag_mandel_to_top(self):
        self._check([LIFE, MANDEL, THIRD], 1, (300, 16), "mandel top")

    def test_drag_life_to_bottom(self):
        self._check([LIFE, MANDEL, THIRD], 0, (300, 1064), "life bottom")

    def test_drag_mandel_to_bottom(self):
        self._check([LIFE, MANDEL, THIRD], 1, (300, 1064), "mandel bottom")


if __name__ == "__main__":
    unittest.main()