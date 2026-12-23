"""The insert-between-rows gesture.

The seam between two row bands is a first-class drop target. A padded hit zone
(the named ``row_gap_hit_pad`` handler attribute) makes it hittable without
aiming at the bare ``gap`` strip, and anchor-side resolution guarantees a seam
aim always opens a row at the seam -- never a join fall-through, even when the
dragged window is the upper band's only member. While the gesture is live over
the seam, the drop hint draws a thin strip centred on the hit zone (the hit
zone itself is unchanged -- only the painted hint thins).

A seam aim in a work area too full to fit the new row at the floor still opens
the row (intent LAY-062, amended 2026-12-21): the whole arrangement compresses
by one uniform factor instead of dissolving the row into the nearest peer, so
the hint, the preview and the landing agree.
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
        self.zoom = 1.0
        self._drag_blocked_edges = set()
    def is_window(self): return True
    def is_task_panel(self): return False
    def move_by(self, dx, dy): self.rect.move_ip(int(dx), int(dy))
    @property
    def display_rect(self):
        if abs(self.zoom - 1.0) < 1e-6:
            return Rect(self.rect)
        return Rect(int(self.rect.x), int(self.rect.y),
                    max(1, round(self.rect.width * self.zoom)),
                    max(1, round(self.rect.height * self.zoom)))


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


def _two_rows():
    """``e`` alone in the upper row; ``a``, ``b`` in the lower row 16 px below.

    Band layout: ``e`` occupies 100..400, ``[a, b]`` occupies 416..716, so the
    seam sits at 400..416 and the padded hit zone is centred on it.
    """
    e = _WindowNode(100, 100, 400, 300)    # band 100..400
    a = _WindowNode(100, 416, 400, 300)    # band 416..716
    b = _WindowNode(600, 416, 400, 300)
    scene = _Scene([e, a, b])
    app = _App(scene)
    h = WindowLayoutHandler(app, scene=scene)
    h.enabled = True
    h.padding = PADDING
    h._row_rows = [[e], [a, b]]
    return h, e, a, b


class TestInsertBetweenRows(unittest.TestCase):
    def test_seam_aim_upper_anchor_opens_a_row_between_rows(self):
        """Re-derivation of the pinned adapter case through the drag path: an
        upper-band anchor inserts the new row after the upper row."""
        top = _WindowNode(100, 100, 600, 300)     # band 100..400
        bottom = _WindowNode(100, 416, 600, 300)  # band 416..716
        dragged = _WindowNode(300, 400, 300, 100)
        scene = _Scene([top, bottom, dragged])
        app = _App(scene)
        h = WindowLayoutHandler(app, scene=scene)
        h.enabled = True
        h.padding = PADDING
        h._row_rows = [[top], [bottom]]
        h.arrange_windows_during_drag(dragged, (300, 430))
        h.arrange_windows_for_drop(
            dragged, (300, 430), immediate=True, promoted_windows=(dragged,)
        )
        self.assertEqual(
            [[top], [dragged], [bottom]],
            [list(row) for row in h._row_rows],
            "a seam aim anchored in the upper band opens a row between the rows",
        )

    def test_seam_aim_lower_anchor_opens_a_row_not_a_join(self):
        """The dragged window is the upper band's only member, so the
        seam anchor falls back to the lower band. A seam aim must still open a row
        at the seam -- the old guard fell through to a join of the lower row."""
        h, e, a, b = _two_rows()
        h.arrange_windows_during_drag(e, (300, 430))
        self.assertTrue(
            any(len(row) == 1 and row[0] is e for row in (h._drag_preview_rows or [])),
            "a seam aim with the dragged window as the upper band's only member "
            "must preview a row of its own, not a join of the lower row",
        )
        h.arrange_windows_for_drop(e, (300, 430), immediate=True, promoted_windows=(e,))
        self.assertEqual(
            [[e], [a, b]],
            [list(row) for row in h._row_rows],
            "the drop commits the seam row the gesture previewed",
        )

    def test_aim_within_the_pad_opens_a_row_at_the_seam(self):
        """One pixel inside the lower band's pad still lands in the seam zone."""
        h, e, a, _b = _two_rows()
        pad = h.row_gap_hit_pad
        aim_y = a.rect.top + pad - 1  # 416 + 39 = 455, inside the zone [360, 456]
        h.arrange_windows_during_drag(e, (300, aim_y))
        h.arrange_windows_for_drop(e, (300, aim_y), immediate=True, promoted_windows=(e,))
        self.assertTrue(
            any(len(row) == 1 and row[0] is e for row in h._row_rows),
            "an aim within the seam pad opens a row at the seam",
        )

    def test_aim_beyond_the_pad_joins_the_lower_band(self):
        """One pixel beyond the lower band's pad is inside the band: a join."""
        h, e, a, b = _two_rows()
        pad = h.row_gap_hit_pad
        aim_y = a.rect.top + pad + 1  # 416 + 41 = 457, beyond the zone, inside the band
        h.arrange_windows_during_drag(e, (300, aim_y))
        h.arrange_windows_for_drop(e, (300, aim_y), immediate=True, promoted_windows=(e,))
        self.assertFalse(
            any(len(row) == 1 and row[0] is e for row in h._row_rows),
            "an aim beyond the seam pad must not open a row",
        )
        self.assertTrue(
            any(e in row and a in row and b in row for row in h._row_rows),
            "an aim beyond the seam pad joins the lower band",
        )

    def test_gap_indicator_is_a_thin_strip_centred_on_the_seam_hit_zone(self):
        """Mid-drag over the seam the hint is a thin work-width strip centred on
        the padded hit zone: the hit zone itself is unchanged, only the painted
        hint thins."""
        h, e, a, _b = _two_rows()
        upper_bottom = e.rect.bottom  # 400
        lower_top = a.rect.top        # 416
        h.arrange_windows_during_drag(e, (300, 430))
        ind = h.drag_drop_indicator()
        self.assertIsNotNone(ind, "a seam aim must show a drop hint")
        self.assertEqual("row", ind.kind)
        pad = h.row_gap_hit_pad
        zone_top = upper_bottom - pad
        zone_bottom = lower_top + pad
        zone_height = zone_bottom - zone_top
        thin = min(zone_height, h.row_drop_indicator_height)
        self.assertEqual(WORK.x, ind.rect.x)
        self.assertEqual(WORK.width, ind.rect.width)
        self.assertEqual(thin, ind.rect.height, "the seam hint is a thin strip, not the full hit zone")
        self.assertEqual(
            zone_top + (zone_height - thin) // 2,
            ind.rect.y,
            "the thin strip is centred on the hit zone",
        )

    def test_row_gap_hit_pad_is_honoured_when_changed(self):
        """Widening ``row_gap_hit_pad`` enlarges the seam zone: an aim that joins
        under the default pad opens a row under the wider one."""
        h, e, _a, _b = _two_rows()
        h.row_gap_hit_pad = 100
        # Default pad 40 -> zone [360, 456]; aim 466 would join. Pad 100 -> zone
        # [300, 516]; aim 466 now opens a row.
        h.arrange_windows_during_drag(e, (300, 466))
        h.arrange_windows_for_drop(e, (300, 466), immediate=True, promoted_windows=(e,))
        self.assertTrue(
            any(len(row) == 1 and row[0] is e for row in h._row_rows),
            "row_gap_hit_pad must widen the seam hit zone",
        )

    def test_seam_insert_in_a_full_work_area_compresses_instead_of_joining(self):
        """A seam aim in a work area too full to fit the new row at the floor
        opens the row anyway (intent LAY-062, amended 2026-12-21): the whole
        arrangement compresses by one uniform factor, so the seam row the hint
        promised persists instead of dissolving into the nearest peer row. The
        old join-nearest fallback merged the window into the lower band here."""
        upper = _WindowNode(100, 16, 400, 360)      # band 16..376
        life = _WindowNode(100, 392, 400, 330)      # band 392..722
        dragged = _WindowNode(600, 392, 300, 330)   # row 2's second member
        lower = _WindowNode(100, 738, 400, 340)     # band 738..1078 (overflows)
        scene = _Scene([upper, life, dragged, lower])
        app = _App(scene)
        h = WindowLayoutHandler(app, scene=scene)
        h.enabled = True
        h.padding = PADDING
        h._row_rows = [[upper], [life, dragged], [lower]]
        # With the dragged window pulled out, the bands total 1030 px and the
        # seam insert needs 3 gaps: 1030 + 48 = 1078 > the 1048 px work area,
        # so the new row cannot fit at the floor -- the arrangement must
        # compress and the seam row must still open.
        h.arrange_windows_during_drag(dragged, (300, 400))
        self.assertTrue(
            any(len(row) == 1 and row[0] is dragged for row in (h._drag_preview_rows or [])),
            "a seam aim must preview the seam row even in a full work area",
        )
        ind = h.drag_drop_indicator()
        self.assertIsNotNone(ind, "the seam hint must show while the gesture is live")
        self.assertEqual("row", ind.kind)
        h.arrange_windows_for_drop(
            dragged, (300, 400), immediate=True, promoted_windows=(dragged,)
        )
        self.assertEqual(
            [[upper], [dragged], [life], [lower]],
            [list(row) for row in h._row_rows],
            "the seam row persists through the commit instead of joining away",
        )
        for window in (upper, dragged, life, lower):
            self.assertLessEqual(
                window.display_rect.bottom, WORK.bottom,
                "the compressed restack fits the work area",
            )


class TestShortBandJoin(unittest.TestCase):
    """A band shorter than the seam pad must stay joinable.

    The demo bug: the Non-Menu window alone in its row has a band shorter than
    ``2 * row_gap_hit_pad``, so the seam zones of its neighbouring rows consumed
    the whole band -- every aim inside it opened a new row and the join indicator
    (``"slot"``) could never be hit. The seam extension into a band is clamped by
    that band's height (``_seam_hit_extension``) so a minimum join region survives
    while the insert-between-rows gesture keeps working near short bands.
    """

    def _three_rows_with_short_middle(self):
        upper = _WindowNode(100, 100, 400, 300)     # band 100..400 (h=300, ext=40)
        short = _WindowNode(100, 416, 200, 54)      # band 416..470 (h=54, ext=11)
        lower = _WindowNode(100, 486, 400, 300)     # band 486..786 (h=300, ext=40)
        dragged = _WindowNode(600, 100, 400, 300)   # member of the upper row
        scene = _Scene([upper, short, lower, dragged])
        app = _App(scene)
        h = WindowLayoutHandler(app, scene=scene)
        h.enabled = True
        h.padding = PADDING
        h._row_rows = [[upper, dragged], [short], [lower]]
        return h, upper, short, lower, dragged

    def test_short_band_centre_aim_joins_instead_of_opening_a_seam_row(self):
        h, _upper, short, _lower, dragged = self._three_rows_with_short_middle()
        # 443 is the short band's join-region centre: outside both clamped seam
        # zones ([360, 427] above, [459, 526] below), inside the band itself.
        aim_y = (416 + 470) // 2
        h.arrange_windows_during_drag(dragged, (300, aim_y))
        self.assertTrue(
            any(short in row and dragged in row for row in (h._drag_preview_rows or [])),
            "an aim inside a short band's join region must preview a join, not a seam row",
        )
        ind = h.drag_drop_indicator()
        self.assertIsNotNone(ind, "the join hint must show for a short band")
        self.assertEqual("slot", ind.kind)
        h.arrange_windows_for_drop(
            dragged, (300, aim_y), immediate=True, promoted_windows=(dragged,)
        )
        self.assertTrue(
            any(short in row and dragged in row for row in h._row_rows),
            "the committed drop must join the short band",
        )

    def test_short_band_edge_aim_still_opens_a_seam_row(self):
        h, _upper, _short, _lower, dragged = self._three_rows_with_short_middle()
        # 420 is inside the short band but within the clamped seam zone of the
        # upper seam ([360, 427]): the insert-between-rows gesture still fires.
        aim_y = 420
        h.arrange_windows_during_drag(dragged, (300, aim_y))
        ind = h.drag_drop_indicator()
        self.assertIsNotNone(ind, "a seam aim near a short band must show a drop hint")
        self.assertEqual("row", ind.kind)
        h.arrange_windows_for_drop(
            dragged, (300, aim_y), immediate=True, promoted_windows=(dragged,)
        )
        self.assertTrue(
            any(len(row) == 1 and row[0] is dragged for row in h._row_rows),
            "an aim within the clamped seam zone still opens a row at the seam",
        )


if __name__ == "__main__":
    unittest.main()
