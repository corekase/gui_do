"""Shelf packing balances row counts without breaking fit."""

from __future__ import annotations

import unittest

from pygame import Rect

from gui_do.layout.shelf_packing import pack_pages


class _Window:
    def __init__(self, name: str) -> None:
        self.control_id = name


class TestRowBalance(unittest.TestCase):
    def test_greedy_rows_are_rebalanced_to_near_equal_counts(self):
        windows = [_Window(str(index)) for index in range(5)]
        rects = {window: Rect(0, 0, 200, 100) for window in windows}
        pages, too_wide = pack_pages(
            windows,
            rects,
            Rect(0, 0, 1000, 500),
            gap=10,
        )

        self.assertEqual(set(), too_wide)
        self.assertEqual(1, len(pages))
        self.assertEqual([1, 2, 2], sorted(len(row) for row in pages[0]))

    def test_two_windows_are_balanced_as_one_per_row(self):
        windows = [_Window(str(index)) for index in range(2)]
        rects = {window: Rect(0, 0, 200, 100) for window in windows}
        pages, _too_wide = pack_pages(
            windows,
            rects,
            Rect(0, 0, 1000, 500),
            gap=10,
        )

        self.assertEqual([1, 1], sorted(len(row) for row in pages[0]))

    def test_row_breaks_are_preserved_when_balancing_would_not_fit(self):
        windows = [_Window(str(index)) for index in range(5)]
        widths = (900, 200, 200, 200, 200)
        rects = {
            window: Rect(0, 0, width, 100)
            for window, width in zip(windows, widths)
        }
        pages, _too_wide = pack_pages(
            windows,
            rects,
            Rect(0, 0, 1000, 500),
            gap=10,
        )

        # Every balanced split puts the 900-wide window in a row with another
        # window, exceeding the work width, so the greedy 4+1 split must survive.
        self.assertEqual([1, 4], sorted(len(row) for row in pages[0]))


if __name__ == "__main__":
    unittest.main()
