"""Row-local drag preview: only the rows a gesture touches react (stage 2).

The model under test (plans/row-local-drag):

* within-row drags keep the row's scale and band; only x positions move;
* a row-to-row join rescales the destination row only -- the source keeps its committed scale
  (D-8) and its band shrinks to the tallest remaining member;
* rows below a change shift position-only (scale invariant, D-2);
* rows appear and vanish on demand while the gesture is still live (D-3 cap-to-fit);
* a nudge inside the committed slot changes nothing.

Fixtures settle through the engine first (``_seed``), then the preview is exercised.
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


def _preview(handler, windows, dragged, topleft, point=None) -> None:
    """Move the dragged window and run one live drag-preview frame.

    *point* is the logical mouse position -- the sole drop coordinate (intent LAY-033).
    It defaults to the window's natural centre, the aim for band gestures.
    """
    dragged.rect.topleft = topleft
    handler.arrange_windows_during_drag(
        dragged, point if point is not None else dragged.rect.center
    )


class TestRowLocalDragPreview(unittest.TestCase):
    def test_a_within_row_drag_leaves_other_rows_untouched(self):
        a = _WindowNode(0, 0, 1400, 200)
        b = _WindowNode(0, 0, 1400, 300)
        c = _WindowNode(0, 0, 300, 300)
        handler = _make_handler([a, b, c])
        _seed(handler, [a, b, c], [[a, b], [c]])
        before_c = (Rect(c.rect), c.zoom)

        # Drag a across b inside row 0's band (aim x past b's centre opens the reorder).
        _preview(handler, [a, b, c], a, (1000, 50))

        self.assertEqual(before_c[0], c.rect, "an untouched row keeps its rect byte-for-byte")
        self.assertAlmostEqual(before_c[1], c.zoom)
        self.assertFalse(
            getattr(c, "_window_tiling_animating", False),
            "an untouched row fires no tween",
        )
        self.assertAlmostEqual(0.68, b.zoom, places=6, msg="the row keeps its committed scale")
        self.assertEqual(0, b.rect.x, "the reordered peer takes the vacated slot")
        self.assertAlmostEqual(0.68, a.zoom, places=6, msg="within-row scale is invariant")

    def test_a_within_row_reorder_keeps_scale_and_band(self):
        a = _WindowNode(0, 0, 1400, 200)
        b = _WindowNode(0, 0, 1400, 300)
        c = _WindowNode(0, 0, 300, 300)
        handler = _make_handler([a, b, c])
        _seed(handler, [a, b, c], [[a, b], [c]])

        _preview(handler, [a, b, c], a, (1000, 50))

        self.assertEqual(0, b.rect.x, "the reorder moved b to the strip head")
        geometry = handler._committed_row_geometry([a, b, c])
        self.assertAlmostEqual(0.68, geometry[0].scale, places=6, msg="row scale invariant")
        self.assertEqual(0, geometry[0].band_top, "band top invariant")
        self.assertEqual(204, geometry[0].band_height, "band height invariant")
        self.assertEqual(220, geometry[1].band_top, "the untouched row keeps its band")
        self.assertEqual(300, geometry[1].band_height)

    def test_a_join_rescales_only_the_destination_row(self):
        a = _WindowNode(0, 0, 1400, 200)
        b = _WindowNode(0, 0, 1400, 300)
        c = _WindowNode(0, 0, 2000, 300)
        d = _WindowNode(0, 0, 300, 250)
        e = _WindowNode(0, 0, 300, 250)
        handler = _make_handler([a, b, c, d, e])
        _seed(handler, [a, b, c, d, e], [[a, b], [c], [d, e]])

        # Drag a into row 1's band (aim x past c's centre lands it beside c).
        _preview(handler, [a, b, c, d, e], a, (500, 200))

        self.assertEqual(0, c.rect.x, "c keeps the head slot; a joined beside it")
        self.assertAlmostEqual(
            0.68, b.zoom, places=6, msg="the source keeps its committed scale (D-8)"
        )
        self.assertAlmostEqual(0.56, c.zoom, places=6, msg="the destination rescales to fit")
        self.assertAlmostEqual(1.0, d.zoom)
        self.assertAlmostEqual(1.0, e.zoom, msg="an untouched row never rescales")
        self.assertEqual(404, d.rect.y, "rows below shift position-only")
        self.assertEqual(404, e.rect.y)
        self.assertEqual(652, d.rect.x, "the shift is vertical only")

    def test_an_edge_aim_opens_a_row_live(self):
        a = _WindowNode(0, 0, 1400, 200)
        b = _WindowNode(0, 0, 1400, 300)
        c = _WindowNode(0, 0, 300, 300)
        handler = _make_handler([a, b, c])
        _seed(handler, [a, b, c], [[a, b], [c]])

        # Drag a's pointer against the work-area top edge while row 0 still holds b: the
        # pointer is the sole drop coordinate, so within the top pad it opens a row (the
        # window's own position no longer decides).
        _preview(handler, [a, b, c], a, (500, 0), point=(550, 10))

        self.assertEqual([[a], [b], [c]], handler._drag_preview_rows, "the row opens live")
        self.assertAlmostEqual(0.68, b.zoom, places=6, msg="the source keeps its scale (D-8)")
        self.assertAlmostEqual(1.0, c.zoom, msg="an untouched row never rescales")
        self.assertEqual(216, b.rect.y, "rows below the new band shift down by h + gap")
        self.assertEqual(436, c.rect.y)

    def test_a_gap_aim_opens_a_row_and_shifts_rows_below(self):
        a = _WindowNode(0, 0, 300, 200)
        b = _WindowNode(0, 0, 300, 300)
        c = _WindowNode(0, 0, 300, 300)
        handler = _make_handler([a, b, c])
        _seed(handler, [a, b, c], [[a, b], [c]])

        # Drag a into the gap between the two bands (aim y in the padded gap strip).
        _preview(handler, [a, b, c], a, (700, 208))

        self.assertAlmostEqual(1.0, b.zoom)
        self.assertAlmostEqual(1.0, c.zoom, msg="an untouched row never rescales")
        self.assertEqual(0, b.rect.y, "rows above the gap keep their committed top")
        # The engine stacks contiguously, so the row below shifts by the full h + gap (D-9).
        self.assertEqual(532, c.rect.y)

    def test_an_emptied_source_row_disappears_live(self):
        a = _WindowNode(0, 0, 300, 200)
        b = _WindowNode(0, 0, 1200, 400)
        c = _WindowNode(0, 0, 1200, 400)
        handler = _make_handler([a, b, c])
        _seed(handler, [a, b, c], [[a], [b, c]])

        # Drag a (the sole member of row 0) into row 1's band.
        _preview(handler, [a, b, c], a, (550, 200))

        # One strip [b, a, c]: c sits past b's drawn width plus a's, proving the merge.
        self.assertEqual(1081, c.rect.x, "a joined between b and c in the surviving row")
        self.assertAlmostEqual(0.699259, b.zoom, places=5, msg="the destination rescales")
        self.assertAlmostEqual(0.699259, c.zoom, places=5, msg="one scale per row (S-I3)")
        self.assertEqual(0, b.rect.y, "the row below shifts up by the removed band + gap")

    def test_a_nudge_changes_nothing(self):
        a = _WindowNode(0, 0, 900, 400)
        b = _WindowNode(0, 0, 900, 400)
        handler = _make_handler([a, b])
        _seed(handler, [a, b], [[a, b]])
        before_b = (Rect(b.rect), b.zoom)

        # A small motion that keeps the aim inside the same slot.
        _preview(handler, [a, b], a, (60, 40))

        self.assertEqual(before_b[0], b.rect, "a nudge does not move the peer")
        self.assertAlmostEqual(before_b[1], b.zoom)
        self.assertFalse(getattr(b, "_window_tiling_animating", False), "no tween restarts")
        self.assertAlmostEqual(1.0, a.zoom, msg="the dragged window keeps its scale")

    def test_a_crowded_destination_previews_the_eviction(self):
        a = _WindowNode(0, 0, 1600, 300)
        b = _WindowNode(0, 0, 1400, 400)
        c = _WindowNode(0, 0, 1400, 400)
        d = _WindowNode(0, 0, 1400, 400)
        handler = _make_handler([a, b, c, d])
        _seed(handler, [a, b, c, d], [[a], [b, c, d]])
        before_b = (Rect(b.rect), b.zoom)

        # Drag a into a row that cannot hold it at the floor: the preview shows the drain.
        _preview(handler, [a, b, c, d], a, (200, 250))

        # One strip [a, c, d]: c sits past a's drawn width, proving b was evicted.
        self.assertEqual(703, c.rect.x, "the eviction previews live")
        self.assertEqual(1320, d.rect.x)
        self.assertEqual(0, c.rect.y, "the merged row stacks at the committed top")
        self.assertEqual(0, d.rect.y)
        self.assertAlmostEqual(0.429091, c.zoom, places=5)
        self.assertAlmostEqual(0.429091, d.zoom, places=5)
        self.assertEqual(before_b[0], b.rect, "an evicted member is not moved by the preview")
        self.assertAlmostEqual(0.449524, b.zoom, places=5)


if __name__ == "__main__":
    unittest.main()
