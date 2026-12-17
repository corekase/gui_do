"""Adapter tests: the handler turns its window set into rows and commits the engine's geometry.

These pin the handoff, not the solver: a committed row is side-by-side, the row shares a scale,
and a row that cannot fit at the zoom minimum reports its own casualty.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.layout.row_layout import row_of
from gui_do.layout.window_layout_handler import WindowLayoutHandler

WORK = Rect(0, 0, 1920, 1080)
SCREEN = (0, 0, 1920, 1080)


class _WindowNode:
    """Minimal window stand-in: rect, zoom, visibility, and a translate."""

    def __init__(self, x: int, y: int, width: int, height: int) -> None:
        self.rect = Rect(x, y, width, height)
        self.zoom = 1.0
        self.visible = True
        self.visible_target = True
        self.visible_alpha = 1.0
        self.visible_scale = 1.0
        self.enabled = True
        self.control_id = f"node-{id(self)}"

    def is_window(self) -> bool:
        return True

    def move_by(self, dx: int, dy: int) -> None:
        self.rect.move_ip(dx, dy)

    def move_to(self, x: int, y: int) -> None:
        self.rect.topleft = (x, y)

    def hide(self) -> None:
        self.visible = False

    def show(self) -> None:
        self.visible = True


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
    return handler, app, scene


class TestRowAdapter(unittest.TestCase):
    def _handler(self, nodes):
        handler, _app, _scene = _make_handler(nodes)
        handler.enabled = True
        handler.gap = 16
        return handler

    def test_two_windows_land_side_by_side_in_one_row(self):
        a = _WindowNode(0, 0, 900, 600)
        b = _WindowNode(0, 0, 900, 600)
        handler = self._handler([a, b])
        handler.commit_row_layout([a, b], WORK, handler._scene_snapshot(), immediate=True)
        self.assertEqual(a.rect.top, b.rect.top, "one row means one band")
        self.assertLess(a.rect.left, b.rect.left, "row order is left to right")
        self.assertAlmostEqual(
            float(getattr(a, "zoom", 1.0)), float(getattr(b, "zoom", 1.0)), places=3
        )
        self.assertEqual(0, row_of(handler._row_rows, a))
        self.assertEqual(0, row_of(handler._row_rows, b))

    def test_a_row_that_cannot_fit_evicts_only_its_oldest(self):
        oldest = _WindowNode(0, 0, 900, 600)
        middle = _WindowNode(0, 0, 900, 600)
        newest = _WindowNode(0, 0, 900, 600)
        handler = self._handler([oldest, middle, newest])
        handler.min_zoom = 0.8
        evicted = handler.commit_row_layout(
            [oldest, middle, newest],
            WORK,
            handler._scene_snapshot(),
            immediate=True,
            recency={oldest: 1, middle: 2, newest: 3},
        )
        self.assertEqual([oldest], evicted, "the least-recently focused member goes")
        surviving = handler._row_rows[0]
        self.assertNotIn(oldest, surviving)
        self.assertIn(middle, surviving)
        self.assertIn(newest, surviving)

    def test_a_new_window_joins_the_last_row(self):
        a = _WindowNode(0, 0, 400, 300)
        b = _WindowNode(0, 0, 400, 300)
        handler = self._handler([a])
        handler.row_state_for([a])
        rows = handler.row_state_for([a, b])
        self.assertEqual([[a, b]], rows, "a newcomer joins the existing row")

    def test_a_departed_window_leaves_its_row_and_the_row_can_close(self):
        a = _WindowNode(0, 0, 400, 300)
        b = _WindowNode(0, 0, 400, 300)
        handler = self._handler([a, b])
        handler.row_state_for([a, b])
        self.assertEqual([[a]], handler.row_state_for([a]), "b left the row")
        self.assertEqual([[a]], handler.row_state_for([a]))


class TestRowDropPolicy(unittest.TestCase):
    """The drop rules, in row terms: an edge opens a row, a band joins one."""

    def _handler(self, nodes):
        handler, _app, _scene = _make_handler(nodes)
        handler.enabled = True
        handler.gap = 16
        return handler

    def test_an_edge_drop_opens_a_new_row_at_the_top(self):
        a = _WindowNode(0, 400, 900, 600)
        b = _WindowNode(950, 400, 900, 600)
        c = _WindowNode(0, 0, 600, 400)
        handler = self._handler([a, b, c])
        handler.row_state_for([a, b])
        handler._row_rows = [[a, b]]
        c.rect = Rect(200, WORK.top, 600, 400)  # its own top edge on the work-area top
        handler.row_drop(c, (500, WORK.top + 20), immediate=True)
        self.assertEqual([[c], [a, b]], handler._row_rows, "a top-edge drop owns a new top row")

    def test_a_drop_inside_a_row_band_joins_that_row(self):
        a = _WindowNode(0, 0, 600, 400)
        b = _WindowNode(0, 0, 600, 400)
        handler = self._handler([a, b])
        handler._row_rows = [[b]]
        # Aim at the middle of the band the survivor occupies: that is what "inside a row" means.
        bands = handler.row_bands([a, b], WORK)
        band_top, band_bottom, _row = bands[0]
        a.rect = Rect(100, band_top + 40, 600, 400)  # clear of the work-area edge band
        handler.row_drop(a, (700, (band_top + band_bottom) // 2), immediate=True)
        self.assertEqual(1, len(handler._row_rows), "the row count must not change")
        self.assertEqual(2, len(handler._row_rows[0]))

    def test_a_drop_between_two_rows_opens_a_row_in_the_gap(self):
        top = _WindowNode(0, 0, 600, 400)
        bottom = _WindowNode(0, 0, 600, 400)
        dragged = _WindowNode(0, 0, 300, 200)
        handler = self._handler([top, bottom, dragged])
        handler._row_rows = [[top], [bottom]]
        # Measure the bands in the handler's own (padded) work area -- the drop is classified
        # against that rect, so a gap computed from the unpadded screen lands inside a row.
        work = handler._work_area_rect(handler._scene_snapshot())
        bands = handler.row_bands([top, bottom], work)
        self.assertEqual(2, len(bands), "setup: two rows to drop between")
        gap = (bands[0][1] + bands[1][0]) // 2
        dragged.rect = Rect(100, gap, 300, 200)  # its own body in the empty band between rows
        handler.row_drop(dragged, (700, gap), immediate=True)
        self.assertEqual(
            [[top], [dragged], [bottom]],
            handler._row_rows,
            "a drop in the gap between two rows must open a row between them",
        )

    def test_a_drop_into_another_row_joins_that_row(self):
        """The reported sequence: three rows, drag the last one into the middle row."""
        first = _WindowNode(0, 0, 400, 300)
        middle = _WindowNode(0, 0, 400, 300)
        last = _WindowNode(0, 0, 400, 300)
        handler = self._handler([first, middle, last])
        handler._row_rows = [[first], [middle], [last]]
        work = handler._work_area_rect(handler._scene_snapshot())
        bands = handler.row_bands([first, middle, last], work)
        self.assertEqual(3, len(handler._row_rows), "setup: three rows")
        aim = (700, (bands[1][0] + bands[1][1]) // 2)  # the middle row's band
        last.rect = Rect(100, aim[1], 400, 300)
        handler.row_drop(last, aim, immediate=True)
        self.assertEqual(
            [[first], [middle, last]],
            [list(row) for row in handler._row_rows],
            "a window dropped into another row must join it and leave its own row",
        )

    def test_the_dragged_window_leaves_its_old_row(self):
        a = _WindowNode(0, 300, 600, 400)
        b = _WindowNode(700, 300, 600, 400)
        handler = self._handler([a, b])
        handler._row_rows = [[a], [b]]
        a.rect = Rect(100, WORK.bottom - 400, 600, 400)  # dragged to the bottom edge
        handler.row_drop(a, (400, WORK.bottom - 20), immediate=True)
        self.assertEqual([[b], [a]], handler._row_rows, "moved, never duplicated")

    def test_a_row_emptied_by_the_move_disappears(self):
        a = _WindowNode(0, 0, 600, 400)
        b = _WindowNode(0, 0, 600, 400)
        handler = self._handler([a, b])
        handler._row_rows = [[a], [b]]
        # Removing the dragged window removes its row, so the survivor's band moves up: aim at
        # the band the layout will actually have.
        handler._row_rows = [[b]]
        bands = handler.row_bands([a, b], WORK)
        target = bands[-1]
        a.rect = Rect(100, target[0] + 40, 600, 400)
        handler.row_drop(a, (900, (target[0] + target[1]) // 2), immediate=True)
        self.assertEqual(1, len(handler._row_rows), "the source row is gone")
        self.assertEqual(2, len(handler._row_rows[0]), "and the drop joined the survivor's row")


class TestRowEviction(unittest.TestCase):
    """Per-row eviction, wired to the app's drain closer."""

    def _handler(self, nodes, *, min_zoom=0.9):
        handler, app, _scene = _make_handler(nodes)
        handler.enabled = True
        handler.gap = 16
        handler.auto_drain_enabled = True
        handler.min_zoom = min_zoom
        closed: list[object] = []
        app.close_window_for_layout_drain = lambda window: closed.append(window)
        return handler, closed

    def test_a_row_below_the_floor_drains_its_oldest_member(self):
        members = [_WindowNode(0, 0, 600, 400) for _ in range(4)]
        handler, closed = self._handler(members)
        handler._row_rows = [list(members)]
        recency = {member: index for index, member in enumerate(members)}
        members[-1].rect = Rect(100, 100, 600, 400)  # dropped inside its own row band
        handler.row_drop(members[-1], (500, 200), immediate=True, recency=recency)
        self.assertEqual([members[0]], closed, "only the least-recently focused member is drained")

    def test_eviction_touches_only_the_row_that_overflowed(self):
        crowded = [_WindowNode(0, 0, 600, 400) for _ in range(4)]
        lonely = _WindowNode(0, 0, 200, 200)
        handler, _closed = self._handler(crowded + [lonely])
        handler._row_rows = [list(crowded), [lonely]]
        recency = {member: index for index, member in enumerate(crowded)}
        recency[lonely] = 99
        _rects, _zooms, evicted = handler.row_layout(
            crowded + [lonely], WORK, recency=recency
        )
        self.assertEqual(1, len(evicted), "one member of the crowded row drains")
        self.assertIn(evicted[0], crowded, "and it comes from that row")
        self.assertNotIn(lonely, evicted, "the other row keeps every member")

    def test_a_drop_that_fits_drains_nothing(self):
        a = _WindowNode(0, 0, 400, 300)
        b = _WindowNode(0, 0, 400, 300)
        handler, closed = self._handler([a, b], min_zoom=0.5)
        handler._row_rows = [[a, b]]
        b.rect = Rect(100, 100, 400, 300)
        handler.row_drop(b, (600, 200), immediate=True, recency={a: 1, b: 2})
        self.assertEqual([], closed, "a layout that fits must not drain anything")


if __name__ == "__main__":
    unittest.main()
