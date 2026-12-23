"""The row-local vertical budget: a join may only take the space the other rows leave.

The defect (reported 2026-12-20): the row-local plan capped only NEW rows. A join
re-scaled the destination row to its pure width fit, discarding the canonical solve's
uniform vertical shrink -- on a shrunk stack the destination un-shrunk toward full size,
the restack pushed rows below past the work-area bottom, and nothing re-applied the
shrink during pure drags, so windows grew until full size and ran off the bottom.

The fix caps a grown row's band to the vertical budget the untouched rows and the
shrinking source leave. These tests pin the mechanism at preview
and commit level, plus the no-ratchet guarantee: when the budget allows, a later join
still rescales freely downward.

Fixtures settle through the engine first (``_seed``); the canonical solve applies a
uniform vertical shrink because the seeded stack is taller than the work area.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.layout.window_layout_handler import WindowLayoutHandler

SCREEN = (0, 0, 1920, 1080)


class _WindowNode:
    """Minimal window stand-in: rect, zoom, visibility, and a translate."""

    def __init__(self, x: int, y: int, width: int, height: int) -> None:
        self.rect = Rect(x, y, width, height)
        self.zoom = 1.0
        self.visible = True
        self.enabled = True
        self.control_id = f"node-{id(self)}"

    def is_window(self) -> bool:
        return True

    def move_by(self, dx: int, dy: int) -> None:
        self.rect.move_ip(dx, dy)


class _Tweens:
    def tween_fn(self, *args, **kwargs):
        return None

    def cancel_all_for_tag(self, tag: str) -> None:
        pass


class _App:
    def __init__(self) -> None:
        self.surface = pygame.Surface((SCREEN[2], SCREEN[3]))
        self.tweens = _Tweens()
        self.theme = None


class _Scene:
    def __init__(self, nodes) -> None:
        self.nodes = list(nodes)

    def bounded_area_rect(self) -> Rect:
        return Rect(SCREEN)


def _make_handler(nodes):
    scene = _Scene(nodes)
    app = _App()
    handler = WindowLayoutHandler(app, scene=scene)
    handler.enabled = True
    handler.gap = 16
    return handler


def _seed(handler, windows, rows) -> None:
    """Seed the row structure and settle the engine solve on it (the fixture pattern)."""
    handler.padding = 0
    handler._row_rows = [list(row) for row in rows]
    snapshot = handler._scene_snapshot()
    work = handler._work_area_rect(snapshot)
    handler.commit_row_layout(list(windows), work, snapshot, immediate=True)


def _drawn_bottom(window) -> int:
    return window.rect.y + max(1, round(window.rect.height * window.zoom))


class TestRowLocalVerticalBudget(unittest.TestCase):
    def test_a_join_on_a_shrunk_stack_stays_within_the_vertical_budget(self):
        a = _WindowNode(0, 0, 600, 600)
        b = _WindowNode(0, 0, 600, 600)
        c = _WindowNode(0, 0, 600, 600)
        d = _WindowNode(0, 0, 600, 600)
        e = _WindowNode(0, 0, 300, 200)
        handler = _make_handler([a, b, c, d, e])
        _seed(handler, [a, b, c, d, e], [[a, b], [c, d], [e]])
        committed = a.zoom
        self.assertLess(committed, 1.0, "the fixture must exercise a canonical shrink")
        before_e = (Rect(e.rect), e.zoom)

        # Drag a into row 1's band. The destination width-fits at 1.0, but the stack is
        # canonically shrunk: the join may only take the space the source and the untouched
        # row leave. a is parked clear of the work-area bottom: the mock carries no
        # display_rect, so the edge rule reads its natural rect, and a natural box
        # overhanging the bottom would classify as a bottom-edge gesture (opening a row)
        # instead of the aimed join this test pins.
        a.rect.topleft = (700, 400)
        handler.arrange_windows_during_drag(a, (900, 700))

        self.assertLessEqual(
            c.zoom, committed + 1e-9,
            "the destination never exceeds the committed shrunk scale",
        )
        self.assertAlmostEqual(
            b.zoom, committed, places=6, msg="the source keeps its committed scale"
        )
        self.assertEqual(before_e[0], e.rect, "an untouched row keeps its rect byte-for-byte")
        self.assertAlmostEqual(e.zoom, before_e[1], places=6, msg="an untouched row never rescales")
        for window in (a, b, c, d, e):
            self.assertLessEqual(
                _drawn_bottom(window), SCREEN[3],
                f"{window.control_id} stays inside the work area",
            )

    def test_a_committed_join_keeps_the_stack_inside_the_work_area(self):
        a = _WindowNode(0, 0, 600, 600)
        b = _WindowNode(0, 0, 600, 600)
        c = _WindowNode(0, 0, 600, 600)
        d = _WindowNode(0, 0, 600, 600)
        handler = _make_handler([a, b, c, d])
        _seed(handler, [a, b, c, d], [[a, b], [c, d]])
        committed = a.zoom
        self.assertLess(committed, 1.0, "the fixture must exercise a canonical shrink")

        # Drag a into row 1 and commit. The body stays off the work-area borders so the
        # gesture is a band join: the pointer aims the row and the order.
        a.rect.topleft = (700, 300)
        handler.arrange_windows_during_drag(a, (900, 700))
        handler.row_drop(a, (900, 700), immediate=True)

        self.assertEqual([[b], [c, a, d]], handler._row_rows)
        for window in (a, b, c, d):
            self.assertLessEqual(
                window.zoom, committed + 1e-9,
                f"{window.control_id} never exceeds the committed shrunk scale",
            )
            self.assertLessEqual(
                _drawn_bottom(window), SCREEN[3],
                f"{window.control_id} stays inside the work area",
            )

    def test_a_later_join_rescales_freely_when_the_budget_allows(self):
        a = _WindowNode(0, 0, 600, 600)
        b = _WindowNode(0, 0, 600, 600)
        c = _WindowNode(0, 0, 600, 600)
        d = _WindowNode(0, 0, 600, 600)
        handler = _make_handler([a, b, c, d])
        _seed(handler, [a, b, c, d], [[a, b], [c, d]])

        # Gesture 1: a joins row 1; the cap holds the destination at the shrunk scale.
        # The body stays off the work-area borders so the gesture is a band join.
        a.rect.topleft = (700, 300)
        handler.arrange_windows_during_drag(a, (900, 700))
        handler.row_drop(a, (900, 700), immediate=True)
        for window in (a, b, c, d):
            self.assertLessEqual(window.zoom, committed_scale(a) + 1e-9)

        # Gesture 2: b joins the same row. The source row empties, the budget is ample,
        # so the width fit binds again -- the cap never freezes a scale in place.
        b.rect.topleft = (700, 300)
        handler.arrange_windows_during_drag(b, (900, 700))
        handler.row_drop(b, (900, 700), immediate=True)

        self.assertEqual(1, len(handler._row_rows), "the emptied source row is gone")
        self.assertAlmostEqual(0.78, a.zoom, places=6, msg="the width fit binds again")
        self.assertAlmostEqual(0.78, b.zoom, places=6)
        self.assertAlmostEqual(0.78, c.zoom, places=6)
        self.assertAlmostEqual(0.78, d.zoom, places=6)
        for window in (a, b, c, d):
            self.assertLessEqual(_drawn_bottom(window), SCREEN[3])

    def test_an_overpacked_join_compresses_the_other_rows_to_fit(self):
        # When the space the other rows leave cannot hold the destination at the commit
        # zoom floor, the floored band overflows the work area unless the non-destination
        # rows compress by one uniform factor (mirroring the new-row compression).
        # Reported: the landed window's row pushed the row below past the work area.
        a = _WindowNode(0, 0, 600, 600)
        b = _WindowNode(0, 0, 600, 600)
        c = _WindowNode(0, 0, 200, 80)
        d = _WindowNode(0, 0, 600, 600)
        handler = _make_handler([a, b, c, d])
        _seed(handler, [a, b, c, d], [[a, b], [c], [d]])
        committed = a.zoom
        self.assertLess(committed, 1.0, "the fixture must exercise a canonical shrink")

        # Drag b (tall) into row 1, which leaves only a sliver of vertical space: the
        # destination floors and the other rows must compress for the stack to fit.
        b.rect.topleft = (700, 500)
        handler.arrange_windows_during_drag(b, (960, 540))
        handler.row_drop(b, (960, 540), immediate=True)

        self.assertEqual([[a], [b, c], [d]], handler._row_rows)
        # The destination sits at the commit zoom floor.
        self.assertAlmostEqual(0.15, b.zoom, places=6)
        self.assertAlmostEqual(0.15, c.zoom, places=6)
        # The source and the untouched row compress by the single uniform factor.
        self.assertLess(a.zoom, committed, "the source row compresses to make room")
        self.assertLess(d.zoom, committed, "the untouched row compresses to make room")
        self.assertAlmostEqual(a.zoom, d.zoom, places=6, msg="one uniform factor")
        # The whole stack fits the work area; the landed window does not cover the row below.
        for window in (a, b, c, d):
            self.assertLessEqual(
                _drawn_bottom(window), SCREEN[3],
                f"{window.control_id} stays inside the work area",
            )
        self.assertLessEqual(
            _drawn_bottom(b), d.rect.y,
            "the landed window does not overlap the row below",
        )


def committed_scale(window) -> float:
    """The zoom the canonical solve committed for the fixture's shrunk stack."""
    return (1080 - 16) / (600 + 600)


if __name__ == "__main__":
    unittest.main()
