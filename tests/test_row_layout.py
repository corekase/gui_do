"""Behavioural tests for the row layout engine.

These pin the product rules, not the arithmetic: a row scales to fit the width, a row that cannot
fit drains its own oldest member, rows stack and shrink together, and an emptied row disappears.
"""

from __future__ import annotations

import unittest

from pygame import Rect

from gui_do.layout.row_layout import (
    add_row,
    insert_in_row,
    layout_rows,
    remove_window,
    row_of,
    row_scale,
)

WORK = Rect(0, 0, 1200, 800)
SIZES = {
    "a": (600, 400),
    "b": (600, 400),
    "c": (600, 400),
    "small": (120, 60),
}


class TestRowScale(unittest.TestCase):
    def test_a_lone_window_is_not_scaled(self):
        self.assertEqual(1.0, row_scale(["a"], SIZES, 1200, 0))

    def test_two_windows_share_the_width(self):
        # 1200 wide, two 600s, no gap: exactly 1.0. Anything wider must scale down.
        self.assertEqual(1.0, row_scale(["a", "b"], SIZES, 1200, 0))
        self.assertAlmostEqual(0.5, row_scale(["a", "b"], SIZES, 600, 0))

    def test_gaps_are_paid_for_out_of_the_width(self):
        # 600 available, 20 gap, two 600s: (600-20)/1200
        self.assertAlmostEqual(580 / 1200, row_scale(["a", "b"], SIZES, 600, 20))


class TestLayoutRows(unittest.TestCase):
    def test_one_window_fills_its_row_at_full_scale(self):
        rects, zooms, rows, evicted = layout_rows([["a"]], SIZES, WORK)
        self.assertEqual(1.0, zooms["a"])
        self.assertEqual([], evicted)
        self.assertEqual([["a"]], rows)
        # A strip narrower than the work area is centred.
        self.assertAlmostEqual(WORK.centerx, rects["a"].centerx, delta=1)

    def test_two_windows_in_a_row_scale_together(self):
        rects, zooms, _rows, _evicted = layout_rows([["a", "b"]], SIZES, WORK, gap=0)
        self.assertEqual(zooms["a"], zooms["b"], "members of a row share one scale")
        drawn = sum(round(SIZES[name][0] * zooms[name]) for name in ("a", "b"))
        self.assertEqual(WORK.width, drawn, "the strip exactly fills the work width")
        self.assertLess(rects["a"].left, rects["b"].left, "row order is left to right")

    def test_a_row_too_small_drains_only_its_own_oldest_member(self):
        # Three 600-wide windows in 1200: scale 0.66 without eviction, below the 0.55 floor at
        # 700 wide. The oldest member of *that* row must go; the other row keeps everything.
        work = Rect(0, 0, 900, 800)
        rows = [["a", "b", "c"], ["small"]]
        _rects, zooms, surviving, evicted = layout_rows(
            rows, SIZES, work, min_zoom=0.55, recency={"a": 3, "b": 2, "c": 1, "small": 9}
        )
        self.assertEqual(["c"], evicted, "only the least-recently focused member is drained")
        self.assertEqual([["a", "b"], ["small"]], surviving)
        self.assertGreaterEqual(zooms["a"], 0.55)
        self.assertIn("small", zooms, "the other row is untouched")

    def test_eviction_stops_once_the_row_fits(self):
        work = Rect(0, 0, 900, 800)
        rows = [["a", "b", "c"]]
        _rects, zooms, surviving, evicted = layout_rows(
            work=work, rows=rows, sizes=SIZES, min_zoom=0.75, recency={"a": 3, "b": 2, "c": 1}
        )
        # 900/1200 = 0.75 exactly with two members, so one eviction is enough.
        self.assertEqual(2, len(surviving[0]))
        self.assertEqual(["c"], evicted)
        self.assertAlmostEqual(0.75, zooms["a"], places=2)

    def test_vertical_overflow_shrinks_every_row_equally(self):
        work = Rect(0, 0, 1200, 500)  # two 400-tall rows cannot fit stacked at full scale
        rects, zooms, _rows, _evicted = layout_rows([["a"], ["b"]], SIZES, work)
        self.assertEqual(zooms["a"], zooms["b"], "shrink is uniform across rows")
        # The rect keeps the window's natural size; the *drawn* box is what must fit.
        bottoms = [
            rect.top + round(rect.height * zooms[name])
            for name, rect in rects.items()
        ]
        self.assertLessEqual(max(bottoms), work.bottom)

    def test_every_window_stays_inside_the_work_area(self):
        work = Rect(0, 0, 1200, 500)
        rows = [["a", "b"], ["c", "small"]]
        rects, _zooms, _rows, _evicted = layout_rows(rows, SIZES, work)
        for name, rect in rects.items():
            drawn = Rect(
                rect.left,
                rect.top,
                round(rect.width * _zooms[name]),
                round(rect.height * _zooms[name]),
            )
            self.assertTrue(
                work.contains(drawn),
                f"{name} drawn box {tuple(drawn)} must stay inside {tuple(work)}",
            )


class TestRowStructure(unittest.TestCase):
    def test_a_new_row_goes_to_the_end_the_user_asked_for(self):
        rows = [["a"]]
        self.assertEqual([["b"], ["a"]], add_row(rows, "b", at_top=True))
        self.assertEqual([["a"], ["b"]], add_row(rows, "b", at_top=False))

    def test_joining_a_row_appends_in_drop_order(self):
        rows = [["a"], ["b"]]
        self.assertEqual([["a", "c"], ["b"]], insert_in_row(rows, "c", 0))
        self.assertEqual([["a"], ["b", "c"]], insert_in_row(rows, "c", 1, position=1))

    def test_the_last_window_leaving_a_row_removes_the_row(self):
        rows = [["a", "b"], ["c"]]
        self.assertEqual([["a", "b"]], remove_window(rows, "c"))
        self.assertEqual([["b"], ["c"]], remove_window(rows, "a"))
        self.assertEqual([], remove_window([["a"]], "a"))

    def test_row_of_finds_the_row_or_none(self):
        rows = [["a"], ["b", "c"]]
        self.assertEqual(1, row_of(rows, "c"))
        self.assertIsNone(row_of(rows, "small"))


if __name__ == "__main__":
    unittest.main()
