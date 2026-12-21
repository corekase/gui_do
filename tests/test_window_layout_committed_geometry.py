"""Committed row geometry is derived, never stored (row-local-drag stage 1, decision D-1).

These pin the derivation: a row's band is the vertical extent of its members' drawn boxes and
the row shares one scale. During a drag session the committed rects/zooms captured at session
start are the source of truth; otherwise the committed reference rects and live zooms are.
"""

from __future__ import annotations

import unittest

import pygame
from pygame import Rect

from gui_do.layout.window_layout_handler import WindowLayoutHandler

WORK = Rect(0, 0, 1920, 1080)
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


class TestCommittedRowGeometry(unittest.TestCase):
    def test_a_multi_row_scene_reports_each_rows_band_and_scale(self):
        a = _WindowNode(0, 0, 600, 400)
        b = _WindowNode(650, 0, 600, 400)
        c = _WindowNode(0, 250, 400, 300)
        a.zoom = 0.5
        b.zoom = 0.5
        handler = _make_handler([a, b, c])
        handler._row_rows = [[a, b], [c]]
        geometry = handler._committed_row_geometry([a, b, c])
        self.assertEqual(2, len(geometry), "one band per row, in row order")
        first, second = geometry
        self.assertEqual([a, b], first.members)
        self.assertEqual(0, first.band_top)
        self.assertEqual(200, first.band_height, "drawn height is natural height times zoom")
        self.assertAlmostEqual(0.5, first.scale)
        self.assertEqual([c], second.members)
        self.assertEqual(250, second.band_top)
        self.assertEqual(300, second.band_height)
        self.assertAlmostEqual(1.0, second.scale)

    def test_a_drag_session_reports_committed_geometry_not_live_positions(self):
        a = _WindowNode(0, 0, 600, 400)
        b = _WindowNode(0, 0, 600, 400)
        handler = _make_handler([a, b])
        handler._row_rows = [[a, b]]
        handler._ensure_drag_session([a, b])
        # The preview moves the window and rescales it; the committed geometry must not follow.
        a.move_by(300, 150)
        a.zoom = 0.8
        geometry = handler._committed_row_geometry([a, b])
        self.assertEqual(1, len(geometry))
        self.assertEqual(0, geometry[0].band_top)
        self.assertEqual(400, geometry[0].band_height)
        self.assertAlmostEqual(1.0, geometry[0].scale)

    def test_a_single_row_scene_reports_one_band(self):
        a = _WindowNode(100, 200, 500, 300)
        handler = _make_handler([a])
        geometry = handler._committed_row_geometry([a])
        self.assertEqual(1, len(geometry))
        self.assertEqual([a], geometry[0].members)
        self.assertEqual(200, geometry[0].band_top)
        self.assertEqual(300, geometry[0].band_height)

    def test_a_hidden_member_holds_no_band_and_empty_rows_vanish(self):
        a = _WindowNode(0, 0, 400, 300)
        hidden = _WindowNode(0, 400, 400, 300)
        c = _WindowNode(0, 0, 400, 300)
        handler = _make_handler([a, hidden, c])
        handler._row_rows = [[a, hidden], [], [c]]
        geometry = handler._committed_row_geometry([a, c])
        self.assertEqual(2, len(geometry), "the hidden member and the empty row hold no band")
        self.assertEqual([a], geometry[0].members)
        self.assertEqual([c], geometry[1].members)

    def test_mixed_member_zooms_report_the_lowest_scale(self):
        a = _WindowNode(0, 0, 600, 400)
        b = _WindowNode(650, 0, 600, 400)
        a.zoom = 0.4
        b.zoom = 0.5
        handler = _make_handler([a, b])
        handler._row_rows = [[a, b]]
        geometry = handler._committed_row_geometry([a, b])
        self.assertAlmostEqual(
            0.4, geometry[0].scale, msg="tween residue reports the lowest zoom"
        )

        a.zoom = 0.5
        b.zoom = 0.5 + 1e-9
        geometry = handler._committed_row_geometry([a, b])
        self.assertAlmostEqual(
            0.5, geometry[0].scale, places=6, msg="equal zooms are one scale"
        )

    def test_geometry_matches_the_committed_engine_solve(self):
        a = _WindowNode(0, 0, 600, 400)
        b = _WindowNode(0, 0, 600, 400)
        c = _WindowNode(0, 0, 800, 500)
        d = _WindowNode(0, 0, 800, 500)
        handler = _make_handler([a, b, c, d])
        handler._row_rows = [[a, b], [c, d]]
        handler.commit_row_layout(
            [a, b, c, d], WORK, handler._scene_snapshot(), immediate=True
        )
        geometry = handler._committed_row_geometry([a, b, c, d])
        self.assertEqual(2, len(geometry))
        for row_geometry, row in zip(geometry, handler._row_rows or []):
            tops = [window.rect.top for window in row]
            bottoms = [
                window.rect.top + round(window.rect.height * float(window.zoom))
                for window in row
            ]
            self.assertEqual(min(tops), row_geometry.band_top)
            self.assertEqual(max(bottoms) - min(tops), row_geometry.band_height)
            self.assertAlmostEqual(row_geometry.scale, float(row[0].zoom), places=6)
        self.assertLess(
            geometry[0].band_top + geometry[0].band_height,
            geometry[1].band_top,
            "committed rows stack without overlapping",
        )


if __name__ == "__main__":
    unittest.main()
