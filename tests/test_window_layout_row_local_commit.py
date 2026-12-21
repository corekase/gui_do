"""Row-local drop commit: the latch is the single source, drain stays per-row (stage 3).

The model under test (plans/row-local-drag):

* a previewed drop commits exactly the previewed structure and geometry (S-I4) -- no engine
  solve runs on the commit path, so the drop cannot disagree with what the gesture showed;
* a drop without a preview derives the local reaction from the committed geometry (D-7/D-8);
* drain evicts per-row through the existing closer path (LAY-034) and the plan geometry
  already excludes the victims, so no re-solve follows the drain;
* the committed-geometry source never survives the gesture: the next session re-captures
  from the fresh committed rects/zooms;
* a repeated identical drop changes nothing (S-I9 change detection).

Fixtures settle through the engine first (``_seed``), then the gesture is exercised.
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
        self.drained: list[object] = []

    def close_window_for_layout_drain(self, window: object) -> bool:
        self.drained.append(window)
        return True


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
    return handler, app


def _seed(handler, windows, rows) -> None:
    """Seed the row structure and settle the engine solve on it (the fixture pattern)."""
    handler.padding = 0
    handler._row_rows = [list(row) for row in rows]
    snapshot = handler._scene_snapshot()
    work = handler._work_area_rect(snapshot)
    handler.commit_row_layout(list(windows), work, snapshot, immediate=True)


class TestRowLocalDropCommit(unittest.TestCase):
    def test_a_previewed_drop_commits_exactly_the_preview(self):
        a = _WindowNode(0, 0, 1400, 200)
        b = _WindowNode(0, 0, 1400, 300)
        c = _WindowNode(0, 0, 300, 300)
        handler, _app = _make_handler([a, b, c])
        _seed(handler, [a, b, c], [[a, b], [c]])

        # Drag a across b inside row 0's band: the preview latches the reorder.
        a.rect.topleft = (1000, 50)
        handler.arrange_windows_during_drag(a, a.rect.center)
        previewed_b = (Rect(b.rect), b.zoom)
        previewed_c = (Rect(c.rect), c.zoom)

        handler.row_drop(a, a.rect.center, immediate=True)

        self.assertEqual([[b, a], [c]], handler._row_rows)
        self.assertEqual(previewed_b[0], b.rect, "the commit is the preview, byte for byte")
        self.assertAlmostEqual(previewed_b[1], b.zoom)
        self.assertEqual(previewed_c[0], c.rect, "an untouched row never moves at commit")
        self.assertAlmostEqual(previewed_c[1], c.zoom)
        self.assertEqual(Rect(968, 34, 1400, 200), a.rect, "the dragged window lands in its slot")
        self.assertAlmostEqual(0.68, a.zoom, places=6)
        self.assertIsNone(handler._drag_preview_rows, "the latch is consumed")
        self.assertIsNone(handler._drag_preview_plan)
        self.assertIsNone(handler._drag_session_rects, "the session ends with the gesture")
        self.assertIsNone(handler._drag_session_zooms)

    def test_a_drop_without_preview_commits_locally(self):
        a = _WindowNode(0, 0, 1400, 200)
        b = _WindowNode(0, 0, 1400, 300)
        c = _WindowNode(0, 0, 2000, 300)
        handler, _app = _make_handler([a, b, c])
        _seed(handler, [a, b, c], [[a, b], [c]])

        # A snap action is a drop without a preview: the local reaction derives from the
        # committed geometry, and the source row keeps its committed scale (D-8).
        handler.row_drop(b, b.rect.center, new_row="top", immediate=True)

        self.assertEqual([[b], [a], [c]], handler._row_rows)
        self.assertAlmostEqual(1.0, b.zoom, msg="the new row fits at full scale")
        self.assertAlmostEqual(
            0.68, a.zoom, places=6, msg="the source keeps its committed scale (D-8)"
        )
        self.assertAlmostEqual(
            0.96, c.zoom, places=6, msg="an untouched row never rescales"
        )
        self.assertEqual(Rect(260, 0, 1400, 300), b.rect)
        self.assertEqual(Rect(484, 316, 1400, 200), a.rect, "rows below shift by the band delta")
        self.assertEqual(Rect(0, 468, 2000, 300), c.rect)

    def test_a_drain_closes_the_evicted_victim(self):
        a = _WindowNode(0, 0, 1600, 300)
        b = _WindowNode(0, 0, 1400, 400)
        c = _WindowNode(0, 0, 1400, 400)
        d = _WindowNode(0, 0, 1400, 400)
        handler, app = _make_handler([a, b, c, d])
        _seed(handler, [a, b, c, d], [[a], [b, c, d]])

        # Drag a into a row that cannot hold it at the floor: the preview shows the drain.
        a.rect.topleft = (200, 250)
        handler.arrange_windows_during_drag(a, a.rect.center)
        self.assertEqual([], app.drained, "the preview never drains")

        evicted = handler.row_drop(a, a.rect.center, immediate=True)

        self.assertEqual([b], evicted)
        self.assertEqual([b], app.drained, "drain closes the evicted victim, per-row only")
        self.assertEqual([[a, c, d]], handler._row_rows)
        self.assertEqual(Rect(703, 0, 1400, 400), c.rect, "the survivors keep the previewed slots")
        self.assertEqual(Rect(1320, 0, 1400, 400), d.rect)
        self.assertEqual(Rect(0, 316, 1400, 400), b.rect, "the victim is not moved by the layout")

    def test_a_commit_refreshes_the_committed_geometry_source(self):
        a = _WindowNode(0, 0, 1400, 200)
        b = _WindowNode(0, 0, 1400, 300)
        c = _WindowNode(0, 0, 300, 300)
        handler, _app = _make_handler([a, b, c])
        _seed(handler, [a, b, c], [[a, b], [c]])

        a.rect.topleft = (1000, 50)
        handler.arrange_windows_during_drag(a, a.rect.center)
        handler.row_drop(a, a.rect.center, immediate=True)
        self.assertIsNone(handler._drag_session_rects)

        # A fresh gesture must re-capture from the committed positions, never a stale
        # pre-drag snapshot: b now lives at the strip head it was previewed into.
        handler.arrange_windows_during_drag(b, b.rect.center)
        self.assertIsNotNone(handler._drag_session_rects)
        self.assertEqual(0, handler._drag_session_rects[b].x, "b re-captured at its new slot")

    def test_a_repeated_drop_is_a_no_op(self):
        a = _WindowNode(0, 0, 1400, 200)
        b = _WindowNode(0, 0, 1400, 300)
        c = _WindowNode(0, 0, 300, 300)
        handler, _app = _make_handler([a, b, c])
        _seed(handler, [a, b, c], [[a, b], [c]])

        a.rect.topleft = (1000, 50)
        handler.arrange_windows_during_drag(a, a.rect.center)
        handler.row_drop(a, a.rect.center, immediate=True)
        settled = (Rect(b.rect), b.zoom, Rect(c.rect), c.zoom)

        # The same drop again: the structure and geometry are already committed, so the
        # change detection skips every window and no tween restarts (S-I9).
        handler.row_drop(a, a.rect.center, immediate=True)

        self.assertEqual(settled, (Rect(b.rect), b.zoom, Rect(c.rect), c.zoom))
        self.assertFalse(getattr(b, "_window_tiling_animating", False))
        self.assertFalse(getattr(c, "_window_tiling_animating", False))
        self.assertEqual([[b, a], [c]], handler._row_rows)


if __name__ == "__main__":
    unittest.main()
