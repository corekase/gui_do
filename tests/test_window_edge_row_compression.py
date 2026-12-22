"""Boundary-row compression: a top/bottom edge drop in a full work area opens a row.

The old fit capped a too-small new row by folding it into the nearest existing
row, so a crowded stack never grew a row: every top/bottom drop landed in a peer
row and the row count never exceeded the window count. The boundary rule
(intent LAY-061) instead compresses the whole arrangement by one uniform factor --
the same vertical shrink the canonical solve applies -- so the dragged window lands
alone at the edge it aimed at instead of merging away (LAY-060 caps the fit;
the interior gap-insert compression of LAY-062 follows the same rule since
2026-12-21 -- the join fallback no longer exists anywhere).

The arrival gate still governs: a window that started flush at an edge does
not open a row on a nudge. The top case therefore drags a window that began in an
interior band, so the border genuinely *arrives* at the top. Each case rebuilds
the fixture so the two directions are independent.

Fixtures settle through the engine first (``_seed``); the seeded stack is taller
than the work area, so the canonical solve shrinks it until it fills the area and
a fourth row can only open by compressing.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.layout.window_layout_handler import WindowLayoutHandler

SCREEN = (0, 0, 1920, 1080)


class _WindowNode:
    """Minimal window stand-in with a zoom-anchored display_rect (as a real control has)."""

    def __init__(self, x: int, y: int, width: int, height: int) -> None:
        self.rect = Rect(x, y, width, height)
        self.zoom = 1.0
        self.visible = True
        self.enabled = True
        self.control_id = f"node-{id(self)}"
        self.children: list = []
        self.parent = None
        self._drag_blocked_edges: set = set()

    def is_window(self) -> bool:
        return True

    def is_task_panel(self) -> bool:
        return False

    def move_by(self, dx: int, dy: int) -> None:
        self.rect.move_ip(int(dx), int(dy))

    @property
    def display_rect(self) -> Rect:
        if abs(self.zoom - 1.0) < 1e-6:
            return Rect(self.rect)
        return Rect(
            int(self.rect.x),
            int(self.rect.y),
            max(1, round(self.rect.width * self.zoom)),
            max(1, round(self.rect.height * self.zoom)),
        )


class _Tweens:
    def tween_fn(self, duration, apply_fn, *, easing=None, on_complete=None, tag=None):
        apply_fn(1.0)
        if on_complete:
            on_complete()

        class H:
            is_complete = True

        return H()

    def cancel_all_for_tag(self, tag: str) -> None:
        pass


class _App:
    def __init__(self) -> None:
        self.surface = pygame.Surface((SCREEN[2], SCREEN[3]))
        self.tweens = _Tweens()
        self.theme = None

    def bounded_area_rect(self) -> Rect:
        return Rect(SCREEN)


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
    handler.padding = 0
    return handler


def _seed(handler, windows, rows) -> None:
    """Seed the row structure and settle the engine solve on it (the fixture pattern)."""
    handler._row_rows = [list(row) for row in rows]
    snapshot = handler._scene_snapshot()
    work = handler._work_area_rect(snapshot)
    handler.commit_row_layout(list(windows), work, snapshot, immediate=True)


def _full_stack():
    """Five 600px windows settled into three rows that fill the work area."""
    nodes = [_WindowNode(0, 0, 600, 600) for _ in range(5)]
    a, b, c, d, e = nodes
    handler = _make_handler(nodes)
    _seed(handler, nodes, [[a, b], [c, d], [e]])
    return handler, a, b, c, d, e


def _drawn_bottom(window) -> int:
    return window.rect.y + max(1, round(window.rect.height * window.zoom))


def _row_of(handler, window):
    for row in (handler._row_rows or []):
        if window in row:
            return row
    return None


def _arrive_at_edge(handler, dragged, edge) -> None:
    """Start the session away from the edge, arrive at it, then commit the drop."""
    snapshot = handler._scene_snapshot()
    work = handler._work_area_rect(snapshot)
    handler.arrange_windows_during_drag(dragged, (int(work.centerx), int(work.centery)))
    drawn_h = max(1, round(dragged.rect.height * dragged.zoom))
    if edge == "bottom":
        dragged.rect.topleft = (
            int(work.centerx) - dragged.rect.width // 2,
            int(work.bottom) - drawn_h,
        )
        point = (int(work.centerx), int(work.bottom) - 1)
    else:
        dragged.rect.topleft = (
            int(work.centerx) - dragged.rect.width // 2,
            int(work.top),
        )
        point = (int(work.centerx), int(work.top) + 1)
    handler.arrange_windows_during_drag(dragged, point)
    handler.arrange_windows_for_drop(dragged, point, immediate=True, promoted_windows=(dragged,))


class TestEdgeRowCompression(unittest.TestCase):
    def test_bottom_edge_drop_in_a_full_stack_opens_a_row_at_the_end(self):
        handler, a, b, c, d, e = _full_stack()
        self.assertEqual(3, len(handler._row_rows), "the fixture starts with three rows")

        # 'a' begins in the top row; its bottom border starts interior, so arriving at
        # the bottom edge is a genuine gesture, not a flush nudge.
        _arrive_at_edge(handler, a, "bottom")

        self.assertEqual(4, len(handler._row_rows), "the stack grew a fourth row")
        home = _row_of(handler, a)
        self.assertIsNotNone(home, "the dragged window must be placed")
        self.assertEqual([a], home, "the dragged window lands alone in its own row")
        self.assertIs(handler._row_rows[-1], home, "the new row is at the end")
        self.assertNotIn(a, _row_of(handler, b) or [], "the old row kept the remaining peers")
        for window in (a, b, c, d, e):
            self.assertLessEqual(
                _drawn_bottom(window), SCREEN[3],
                f"{window.control_id} stays inside the work area after compression",
            )

    def test_top_edge_drop_in_a_full_stack_opens_a_row_at_the_beginning(self):
        handler, a, b, c, d, e = _full_stack()
        self.assertEqual(3, len(handler._row_rows), "the fixture starts with three rows")

        # 'c' begins in the interior middle band; both its borders start clear of the
        # work-area edges, so arriving at the top edge is a genuine gesture.
        _arrive_at_edge(handler, c, "top")

        self.assertEqual(4, len(handler._row_rows), "the stack grew a fourth row")
        home = _row_of(handler, c)
        self.assertIsNotNone(home, "the dragged window must be placed")
        self.assertEqual([c], home, "the dragged window lands alone in its own row")
        self.assertIs(handler._row_rows[0], home, "the new row is at the beginning")
        for window in (a, b, c, d, e):
            self.assertLessEqual(
                _drawn_bottom(window), SCREEN[3],
                f"{window.control_id} stays inside the work area after compression",
            )

    def test_a_flush_bottom_nudge_still_joins_without_opening_a_row(self):
        handler, _a, _b, _c, _d, e = _full_stack()
        # Park 'e' flush at the bottom from the start, then nudge: the border never
        # arrived, so the gesture must join a band instead of opening a row.
        drawn_h = max(1, round(e.rect.height * e.zoom))
        e.rect.topleft = (int(handler._work_area_rect(handler._scene_snapshot()).centerx)
                          - e.rect.width // 2,
                          int(handler._work_area_rect(handler._scene_snapshot()).bottom) - drawn_h)
        handler.arrange_windows_during_drag(e, (900, 900))  # session captures the flush body
        handler.arrange_windows_for_drop(e, (900, 900), immediate=True, promoted_windows=(e,))
        self.assertEqual(3, len(handler._row_rows), "a flush-bottom nudge opens no new row")


if __name__ == "__main__":
    unittest.main()
