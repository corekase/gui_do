"""Item-2 edge rules: border-contact classification and the arrival gate.

While a window is dragged, its borders are compared against the work-area
borders to derive the drop intent (D-3):

* left border at the work area's left    -> splice at the row head;
* right border at the work area's right  -> splice at the row end;
* top border arriving at the work area's top    -> a new row at the beginning;
* bottom border arriving at the work area's bottom -> a new row at the end.

Top/bottom are row-creating and gated by *arrival* (D-4): they fire only when
the live border reaches the edge and the session-start border was not there, so
a window that was already flush at an edge does not open a new row on a nudge.
Left/right are row-joining and fire on contact alone (re-inserting at the end a
row already occupies is a fixed point). Horizontal contact outranks vertical
(a corner splices, never opens a row); a box taller than the work area that
contacts both vertical edges lets the nearer edge decide (D-5). The latched
clamp-refusal set no longer feeds classification, so a direction reversal within
one gesture cannot force-open or end-splice a row.

The harness mirrors tests/test_border_padding_drop.py: a padded work area,
two clear peers forming a band, and the dragged window e.
"""
import unittest

from pygame import Rect

from gui_do.layout.window_layout_handler import WindowLayoutHandler

SCREEN = (0, 0, 1920, 1080)
PADDING = 16
WORK = Rect(PADDING, PADDING, SCREEN[2] - 2 * PADDING, SCREEN[3] - 2 * PADDING)


class _Surface:
    def __init__(self, rect): self._rect = Rect(rect)
    def get_rect(self): return Rect(self._rect)


class _Scene:
    def __init__(self, nodes): self.nodes = list(nodes)


class _WindowNode:
    def __init__(self, x, y, w, h, *, visible=True):
        self.rect = Rect(int(x), int(y), int(w), int(h))
        self.visible = bool(visible)
        self.children = []
        self.parent = None
    def is_window(self): return True
    def is_task_panel(self): return False
    def move_by(self, dx, dy): self.rect.move_ip(int(dx), int(dy))


class _ImmediateTweens:
    def tween_fn(self, duration, apply_fn, *, easing=None, on_complete=None, tag=None):
        apply_fn(1.0)
        if on_complete:
            on_complete()

        class H:
            is_complete = True
        return H()
    def cancel_all_for_tag(self, tag): return None


class _App:
    def __init__(self, scene, bounded=None):
        self.surface = _Surface(SCREEN)
        self.scene = scene
        self.tweens = _ImmediateTweens()
        self._bounded = bounded if bounded is not None else SCREEN
    def bounded_area_rect(self): return Rect(self._bounded)


def make(e_rect=(700, 400, 400, 300)):
    """Two clear peers (a, b) forming a band, plus the dragged window e at e_rect."""
    a = _WindowNode(0, 100, 400, 300)
    b = _WindowNode(500, 100, 400, 300)
    e = _WindowNode(*e_rect)
    scene = _Scene([a, b, e])
    app = _App(scene)
    h = WindowLayoutHandler(app, scene=scene)
    h.enabled = True
    h.padding = PADDING
    return h, a, b, e


def _row_of(h, e):
    for row in (h._row_rows or []):
        if e in row:
            return row
    return None


class TestBorderEdgeRules(unittest.TestCase):
    def test_left_border_contact_splices_at_the_row_head(self):
        h, _a, _b, e = make()
        e.rect.topleft = (8, 400)  # left border 8 <= work.left + pad (44)
        h.arrange_windows_for_drop(e, (900, 550), immediate=True, promoted_windows=(e,))
        home = _row_of(h, e)
        self.assertIsNotNone(home, "the dragged window must be placed")
        self.assertIs(home[0], e, "left contact splices at the row head")

    def test_right_border_contact_splices_at_the_row_end(self):
        h, _a, _b, e = make()
        e.rect.topleft = (WORK.right - 400 + 8, 400)  # right border >= work.right - pad
        h.arrange_windows_for_drop(e, (900, 550), immediate=True, promoted_windows=(e,))
        home = _row_of(h, e)
        self.assertIsNotNone(home, "the dragged window must be placed")
        self.assertIs(home[-1], e, "right contact splices at the row end")

    def test_top_arrival_opens_a_row_at_the_beginning(self):
        h, _a, _b, e = make()
        h.arrange_windows_during_drag(e, (900, 550))  # session captures the interior body
        e.rect.topleft = (700, WORK.top - 9)  # arrive at the top (top=7 <= 44)
        h.arrange_windows_during_drag(e, (900, 50))  # reclassify at the top
        h.arrange_windows_for_drop(e, (900, 50), immediate=True, promoted_windows=(e,))
        self.assertEqual([e], h._row_rows[0], "top arrival opens a new row at the beginning")

    def test_bottom_arrival_opens_a_row_at_the_end(self):
        h, _a, _b, e = make()
        h.arrange_windows_during_drag(e, (900, 550))  # session captures the interior body
        e.rect.topleft = (700, WORK.bottom - 299)  # bottom=1065 >= work.bottom - pad (1036)
        h.arrange_windows_during_drag(e, (900, 1000))  # reclassify at the bottom
        h.arrange_windows_for_drop(e, (900, 1000), immediate=True, promoted_windows=(e,))
        self.assertEqual([e], h._row_rows[-1], "bottom arrival opens a new row at the end")

    def test_flush_top_nudge_joins_the_band_without_opening_a_row(self):
        h, a, _b, e = make((700, WORK.top - 9, 400, 300))  # flush at the top from the start
        h.arrange_windows_during_drag(e, (900, 550))  # session captures the flush-top body
        self.assertEqual(Rect(700, WORK.top - 9, 400, 300), h._drag_session_rects[e])
        e.rect.topleft = (700, WORK.top - 9)  # nudge: stay flush -- the border never arrived
        h.arrange_windows_during_drag(e, (900, 50))
        h.arrange_windows_for_drop(e, (900, 50), immediate=True, promoted_windows=(e,))
        home = _row_of(h, e)
        self.assertEqual(1, len(h._row_rows), "a flush-top nudge must not open a new row")
        self.assertIn(a, home, "the window joins the band instead")

    def test_corner_contact_prefers_the_horizontal_splice(self):
        h, _a, _b, e = make((8, 8, 400, 300))  # top + left corner
        h.arrange_windows_for_drop(e, (900, 550), immediate=True, promoted_windows=(e,))
        home = _row_of(h, e)
        self.assertIsNotNone(home, "the dragged window must be placed")
        self.assertIs(home[0], e, "horizontal contact outranks vertical: splice, never open a row")
        self.assertEqual(1, len(h._row_rows), "a corner splice must not open a new row")

    def test_tall_window_contact_lets_the_nearer_edge_decide(self):
        # Taller than the work area: both vertical borders contact; the nearer edge wins.
        h, _a, _b, e = make((700, 0, 400, 1100))  # top overshoot 16, bottom overshoot 36
        h.arrange_windows_for_drop(e, (900, 50), immediate=True, promoted_windows=(e,))
        self.assertEqual(
            [e], h._row_rows[0], "the nearer (top) edge opens the row at the beginning"
        )
        h, _a, _b, e = make((700, -40, 400, 1120))  # top overshoot 56, bottom overshoot 16
        h.arrange_windows_for_drop(e, (900, 1000), immediate=True, promoted_windows=(e,))
        self.assertEqual(
            [e], h._row_rows[-1], "the nearer (bottom) edge opens the row at the end"
        )

    def test_direction_reversal_does_not_latch_the_edge(self):
        h, _a, _b, e = make()  # interior (700, 400)
        h.arrange_windows_during_drag(e, (900, 550))  # session captures the interior body
        e.rect.topleft = (WORK.right - 400 + 8, 400)  # push right (right contact)
        h.arrange_windows_during_drag(e, (900, 550))  # preview at the right
        e.rect.topleft = (700, 400)  # move back to the interior
        h.arrange_windows_during_drag(e, (400, 250))  # re-preview, aim over the band
        h.arrange_windows_for_drop(e, (400, 250), immediate=True, promoted_windows=(e,))
        home = _row_of(h, e)
        self.assertIsNotNone(home, "the window must be placed after a reversal")
        self.assertIsNot(
            home[-1], e, "a reversal must not end-splice: the latched clamp set is gone"
        )


if __name__ == "__main__":
    unittest.main()
