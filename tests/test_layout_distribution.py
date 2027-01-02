"""Distribution-invariant tests for the layout engines.

Layout engines split a container's space among N participants.  Per-participant
truncation used to strand the remainder (3 tracks over 101 px gave 33/33/33 =
99, flex shrink over-applied nothing and overflowed the container, justify
gaps lost pixels).  These tests pin the invariant enforced by
:func:`gui_do.layout.distribution.distribute`: the parts sum to the total
exactly and no part deviates from its fair share by more than one pixel.

Red-then-green: every engine test below fails against per-participant
truncation and passes only with exact distribution.
"""
import unittest
from types import SimpleNamespace

import pygame
from pygame import Rect

from gui_do.layout.distribution import distribute
from gui_do.layout.grid_layout import GridLayout, GridTrack, GridPlacement
from gui_do.layout.flex_layout import FlexLayout, FlexItem, FlexDirection, FlexJustify
from gui_do.layout.cell_caret_layout import CellCaretLayout
from gui_do.features.scene.layout_geometry import (
    RowBoundsCalculator,
    centered_horizontal_strip_layout,
    column_flow_anchors_for,
    split_columns,
)

pygame.init()


def _node(w: int, h: int, x: int = 0, y: int = 0) -> SimpleNamespace:
    return SimpleNamespace(rect=Rect(x, y, w, h))


def _flex_item(w: int, h: int, **kwargs) -> FlexItem:
    return FlexItem(node=_node(w, h), **kwargs)


# ===========================================================================
# distribute — the authority itself
# ===========================================================================


class TestDistribute(unittest.TestCase):
    def test_equal_split_ties_go_to_earliest_slots(self):
        # partition_rects convention: first slots take the extra pixel.
        self.assertEqual([34, 33, 33], distribute(100, [1, 1, 1]))
        self.assertEqual([34, 34, 33], distribute(101, [1, 1, 1]))
        self.assertEqual([22, 21], distribute(43, [1, 1]))

    def test_weighted_split_largest_remainder(self):
        self.assertEqual([7, 3], distribute(10, [2, 1]))
        self.assertEqual([17, 33, 50], distribute(100, [1, 2, 3]))
        self.assertEqual([15, 31, 15], distribute(61, [0.5, 1, 0.5]))

    def test_sum_equals_total_for_every_combination(self):
        for total in range(0, 200):
            for n in range(1, 8):
                parts = distribute(total, [1.0] * n)
                self.assertEqual(total, sum(parts), f"total={total} n={n}")
                if parts:
                    self.assertLessEqual(max(parts) - min(parts), 1)

    def test_weighted_sum_equals_total(self):
        for total in range(0, 150):
            parts = distribute(total, [1, 2, 3])
            self.assertEqual(total, sum(parts))

    def test_zero_and_negative_totals(self):
        self.assertEqual([0, 0], distribute(0, [1, 1]))
        self.assertEqual([0, 0], distribute(-5, [1, 1]))

    def test_zero_weights_receive_nothing(self):
        self.assertEqual([0, 0], distribute(7, [0, 0]))
        self.assertEqual([0, 7], distribute(7, [0, 1]))

    def test_empty_weights(self):
        self.assertEqual([], distribute(10, []))

    def test_deterministic(self):
        self.assertEqual(distribute(101, [1, 1, 1]), distribute(101, [1, 1, 1]))

    def test_float_noise_self_corrects(self):
        # 0.1 + 0.2 + 0.7 != 1.0 exactly in float; the split must still be exact.
        parts = distribute(10, [0.1, 0.2, 0.7])
        self.assertEqual(10, sum(parts))


# ===========================================================================
# GridLayout — fr tracks partition the container exactly
# ===========================================================================


class TestGridLayoutFrDistribution(unittest.TestCase):
    def _apply_fr(self, col_tracks, width, gap=0):
        layout = GridLayout(
            row_tracks=[GridTrack(200)],
            col_tracks=col_tracks,
            gap=gap,
        )
        nodes = [_node(0, 0) for _ in col_tracks]
        for i, node in enumerate(nodes):
            layout.place(node, GridPlacement(row=0, col=i))
        layout.apply(Rect(0, 0, width, 200))
        return nodes

    def test_three_fr_tracks_over_odd_width(self):
        nodes = self._apply_fr([GridTrack("1fr")] * 3, 101)
        widths = [n.rect.width for n in nodes]
        self.assertEqual(101, sum(widths))
        self.assertEqual([34, 34, 33], widths)
        # Origins track the distributed widths exactly.
        self.assertEqual(34, nodes[1].rect.x)
        self.assertEqual(68, nodes[2].rect.x)
        self.assertEqual(101, nodes[2].rect.right)

    def test_weighted_fr_tracks_over_odd_width(self):
        nodes = self._apply_fr([GridTrack("2.5fr"), GridTrack("1fr")], 100)
        widths = [n.rect.width for n in nodes]
        self.assertEqual(100, sum(widths))
        self.assertEqual([71, 29], widths)

    def test_fr_tracks_with_gap_fill_container_exactly(self):
        nodes = self._apply_fr([GridTrack("1fr")] * 3, 100, gap=5)
        widths = [n.rect.width for n in nodes]
        self.assertEqual([30, 30, 30], widths)
        self.assertEqual(100, nodes[2].rect.right)

    def test_min_size_clamp_still_applies(self):
        nodes = self._apply_fr([GridTrack("1fr", min_size=40)] * 3, 60)
        for n in nodes:
            self.assertGreaterEqual(n.rect.width, 40)


# ===========================================================================
# FlexLayout — grow / shrink / justify distribute exactly
# ===========================================================================


class TestFlexLayoutDistribution(unittest.TestCase):
    def test_grow_odd_surplus_fills_container(self):
        layout = FlexLayout(direction=FlexDirection.ROW, gap=0)
        items = [_flex_item(0, 40, grow=1, basis=0) for _ in range(3)]
        layout.items = items
        layout.apply(Rect(0, 0, 101, 200))
        widths = [i.node.rect.width for i in items]
        self.assertEqual(101, sum(widths))
        self.assertEqual([34, 34, 33], widths)
        self.assertEqual(101, items[2].node.rect.right)

    def test_grow_with_gap_fills_container(self):
        layout = FlexLayout(direction=FlexDirection.ROW, gap=5)
        items = [_flex_item(0, 40, grow=1, basis=0) for _ in range(3)]
        layout.items = items
        layout.apply(Rect(0, 0, 105, 200))
        widths = [i.node.rect.width for i in items]
        self.assertEqual(95, sum(widths))  # 105 - 2*5 gap
        self.assertEqual(105, items[2].node.rect.right)

    def test_grow_weighted_odd_surplus(self):
        layout = FlexLayout(direction=FlexDirection.ROW, gap=0)
        items = [_flex_item(0, 40, grow=2, basis=0), _flex_item(0, 40, grow=1, basis=0)]
        layout.items = items
        layout.apply(Rect(0, 0, 101, 200))
        widths = [i.node.rect.width for i in items]
        self.assertEqual(101, sum(widths))
        self.assertEqual([67, 34], widths)

    def test_shrink_odd_deficit_does_not_overflow(self):
        # 3x50 basis in a 100 container: deficit 50. Truncation used to
        # reduce each by int(50/3)=16 -> sizes 34/34/34 = 102 (overflow).
        layout = FlexLayout(direction=FlexDirection.ROW, gap=0)
        items = [_flex_item(50, 40, shrink=1) for _ in range(3)]
        layout.items = items
        layout.apply(Rect(0, 0, 100, 200))
        widths = [i.node.rect.width for i in items]
        self.assertEqual(100, sum(widths))
        self.assertEqual([33, 33, 34], widths)

    def test_space_between_odd_remaining_lands_flush(self):
        layout = FlexLayout(direction=FlexDirection.ROW, gap=0, justify=FlexJustify.SPACE_BETWEEN)
        items = [_flex_item(20, 40) for _ in range(3)]
        layout.items = items
        layout.apply(Rect(0, 0, 103, 200))
        # remaining = 103 - 60 = 43 -> gaps [22, 21]
        self.assertEqual(0, items[0].node.rect.x)
        self.assertEqual(42, items[1].node.rect.x)
        self.assertEqual(83, items[2].node.rect.x)
        self.assertEqual(103, items[2].node.rect.right)

    def test_space_between_two_items_unchanged(self):
        layout = FlexLayout(direction=FlexDirection.ROW, gap=0, justify=FlexJustify.SPACE_BETWEEN)
        items = [_flex_item(80, 40), _flex_item(80, 40)]
        layout.items = items
        layout.apply(Rect(0, 0, 400, 200))
        self.assertEqual(0, items[0].node.rect.x)
        self.assertEqual(320, items[1].node.rect.x)
        self.assertEqual(400, items[1].node.rect.right)

    def test_space_around_is_symmetric_and_exact(self):
        layout = FlexLayout(direction=FlexDirection.ROW, gap=0, justify=FlexJustify.SPACE_AROUND)
        items = [_flex_item(20, 40), _flex_item(20, 40)]
        layout.items = items
        layout.apply(Rect(0, 0, 101, 200))
        # remaining = 61 -> slots [15, 31, 15] (half-space edges, full inner)
        self.assertEqual(15, items[0].node.rect.x)
        self.assertEqual(66, items[1].node.rect.x)
        left_space = items[0].node.rect.x
        right_space = 101 - items[1].node.rect.right
        self.assertEqual(left_space, right_space)

    def test_grow_max_size_still_caps(self):
        layout = FlexLayout(direction=FlexDirection.ROW, gap=0)
        item = _flex_item(0, 40, grow=1, basis=0, max_size=50)
        layout.items = [item]
        layout.apply(Rect(0, 0, 400, 200))
        self.assertLessEqual(item.node.rect.width, 50)


# ===========================================================================
# split_columns — columns tile the bounds exactly
# ===========================================================================


class TestSplitColumnsDistribution(unittest.TestCase):
    def test_cell_caret_odd_width_tiles_exactly(self):
        cols = CellCaretLayout.split_columns(Rect(0, 0, 101, 50), count=3, gap=0)
        widths = [c.width for c in cols]
        self.assertEqual(101, sum(widths))
        self.assertEqual(101, cols[-1].right)
        self.assertEqual([34, 34, 33], widths)

    def test_cell_caret_with_gap_tiles_exactly(self):
        cols = CellCaretLayout.split_columns(Rect(0, 0, 101, 50), count=3, gap=4)
        # usable = 101 - 8 = 93 -> [31, 31, 31]; total = 93 + 8 = 101
        self.assertEqual(101, cols[-1].right)

    def test_cell_caret_max_width_caps_each_column(self):
        cols = CellCaretLayout.split_columns(
            Rect(0, 0, 101, 50), count=3, gap=0, max_width=30
        )
        for c in cols:
            self.assertLessEqual(c.width, 30)

    def test_cell_caret_min_width_floor(self):
        cols = CellCaretLayout.split_columns(Rect(0, 0, 60, 50), count=3, gap=0, min_width=40)
        for c in cols:
            self.assertGreaterEqual(c.width, 40)

    def test_centered_split_pins_unchanged(self):
        # Even-split regression pin: max_width=220 path from the old suite.
        cols = CellCaretLayout.split_columns(
            Rect(0, 0, 500, 120), count=2, gap=8, min_width=180, max_width=220, align="center"
        )
        self.assertEqual(Rect(26, 0, 220, 120), cols[0])
        self.assertEqual(Rect(254, 0, 220, 120), cols[1])

    def test_layout_geometry_split_columns_odd_width(self):
        cols = split_columns(Rect(0, 0, 101, 50), count=3, gap=0)
        widths = [c.width for c in cols]
        self.assertEqual(101, sum(widths))
        self.assertEqual(101, cols[-1].right)

    def test_layout_geometry_min_width_floor(self):
        cols = split_columns(Rect(0, 0, 60, 50), count=3, gap=0, min_width=40)
        for c in cols:
            self.assertGreaterEqual(c.width, 40)


# ===========================================================================
# RowBoundsCalculator — rows fill the height exactly
# ===========================================================================


class TestRowBoundsDistribution(unittest.TestCase):
    def test_odd_height_rows_fill_exactly(self):
        spans = RowBoundsCalculator.calculate(num_rows=3, height=101, padding=0)
        heights = [end - start for start, end in spans]
        self.assertEqual(101, sum(heights))
        self.assertEqual(101, spans[-1][1])
        self.assertEqual([(0, 34), (34, 68), (68, 101)], spans)

    def test_padding_rows_end_at_height(self):
        spans = RowBoundsCalculator.calculate(num_rows=3, height=109, padding=4)
        # usable = 109 - 8 = 101 -> [34, 34, 33]
        self.assertEqual(109, spans[-1][1])
        self.assertEqual([(0, 34), (38, 72), (76, 109)], spans)

    def test_even_split_unchanged(self):
        spans = RowBoundsCalculator.calculate(num_rows=2, height=100, padding=0)
        self.assertEqual([(0, 50), (50, 100)], spans)


# ===========================================================================
# column_flow_anchors_for — cells tile the box exactly
# ===========================================================================


class TestColumnFlowAnchorsDistribution(unittest.TestCase):
    def test_odd_width_cells_tile_horizontally(self):
        anchors = column_flow_anchors_for(
            Rect(0, 0, 101, 100), 3, overall_rows=3, overall_columns=1,
            column_spacing=0, row_spacing=0,
        )
        widths = [a.width for a in anchors]
        self.assertEqual(101, sum(widths))
        self.assertEqual(101, anchors[-1].right)
        self.assertEqual([0, 34, 68], [a.x for a in anchors])

    def test_odd_height_cells_tile_vertically(self):
        anchors = column_flow_anchors_for(
            Rect(0, 0, 100, 101), 3, overall_rows=1, overall_columns=3,
            column_spacing=0, row_spacing=0,
        )
        bottoms = [a.bottom for a in anchors]
        self.assertEqual(101, bottoms[-1])
        self.assertEqual([0, 34, 68], [a.y for a in anchors])

    def test_span_width_sums_distributed_cells(self):
        anchors = column_flow_anchors_for(
            Rect(0, 0, 101, 100), 2, overall_rows=3, overall_columns=1, column_span=2,
            column_spacing=0, row_spacing=0,
        )
        # span 2 over cells [34, 34] -> 68 + 0 gap
        self.assertEqual(68, anchors[0].width)

    def test_even_split_unchanged(self):
        anchors = column_flow_anchors_for(
            Rect(0, 0, 800, 400), 4, overall_rows=4, overall_columns=1,
            column_spacing=0, row_spacing=0,
        )
        self.assertEqual(4, len(anchors))
        self.assertEqual(200, anchors[0].width)


# ===========================================================================
# centered_horizontal_strip_layout — strip fills exactly
# ===========================================================================


class TestCenteredStripDistribution(unittest.TestCase):
    def test_odd_width_slots_fill_strip(self):
        rects = centered_horizontal_strip_layout(
            left=0, width=101, y=0, item_count=3, item_height=10, spacing=0
        )
        widths = [r.width for r in rects]
        self.assertEqual(101, sum(widths))
        self.assertEqual(101, rects[-1].right)
        self.assertEqual(0, rects[0].left)  # exact fit -> no centering slack

    def test_spacing_slots_fill_strip(self):
        rects = centered_horizontal_strip_layout(
            left=0, width=101, y=0, item_count=3, item_height=10, spacing=4
        )
        # usable = 101 - 8 = 93 -> [31, 31, 31]; total = 93 + 8 = 101
        self.assertEqual(101, rects[-1].right)
        self.assertGreater(rects[1].left, rects[0].right)

    def test_left_offset_preserved(self):
        rects = centered_horizontal_strip_layout(
            left=10, width=101, y=0, item_count=3, item_height=10, spacing=0
        )
        self.assertEqual(10, rects[0].left)
        self.assertEqual(111, rects[-1].right)


if __name__ == "__main__":
    unittest.main()
