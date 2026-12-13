"""Pure level-oriented shelf packing for window tiling.

The solver has no widget or application knowledge: callers pass an ordered list
of windows, one rect per window (only its **size** is read) and the work-area
rect. It returns pages of shelves, the absolute target of every window, and the
page layering used for z-order.

The packing model (Coffman et al. 1980, "Performance Bounds for Level-Oriented
Two-Dimensional Packing Algorithms"; Baker & Schwarz 1983, "Shelf Algorithms for
Two-Dimensional Packing") is:

* a **shelf** is one row of windows sharing a top edge;
* a **page** is one work-area-sized bin of shelves, centered vertically;
* each shelf is centered horizontally and takes the height of its tallest
  member;
* a window wraps to a new shelf when it would exceed the work width, and opens
  a new page when the shelf it would start cannot fit the work height.

Packing consumes sizes only, so a solve is position independent: repeating it
with the same order, sizes and work area reproduces the same layout.
"""

from __future__ import annotations

from dataclasses import dataclass

from pygame import Rect

# A "shelf" is an ordered list of windows that share a row (aligned titlebars).
Shelf = list[object]
# A "page" is an ordered list of shelves packed into one work-area-sized bin.
Page = list[Shelf]


@dataclass
class Layout:
    """A solved layout: pages of shelves plus the absolute target of every window."""

    pages: list[Page]
    page_layers: list[list[object]]
    placements: dict[object, tuple[int, int]]
    too_wide: set[object]


@dataclass
class Row:
    """A spatial row: windows sharing a top edge."""

    top: int
    items: list[object]


@dataclass
class RowBand:
    """A spatial row with its vertical extent, z-rank and packing start index.

    Used by drop resolution: the band decides which row contains the pointer,
    the z-rank picks the frontmost of several containing rows, and the start
    index is where the row begins in reading order.
    """

    row: list[object]
    top: int
    bottom: int
    z_rank: int
    start_index: int


def fit_height(window: object, rects: dict[object, Rect], work: Rect) -> int:
    """Height a window occupies in a shelf: never taller than the work area."""
    return min(max(1, int(rects[window].height)), max(1, int(work.height)))


def shelf_height(shelf: Shelf, rects: dict[object, Rect], work: Rect) -> int:
    if not shelf:
        return 0
    return max(fit_height(window, rects, work) for window in shelf)


def page_height(page: Page, rects: dict[object, Rect], work: Rect, gap: int) -> int:
    if not page:
        return 0
    total = sum(shelf_height(shelf, rects, work) for shelf in page)
    return total + gap * (len(page) - 1)


def pack_pages(
    order: list[object],
    rects: dict[object, Rect],
    work: Rect,
    gap: int,
    force_row_before: set[object] | None = None,
    force_page_before: set[object] | None = None,
) -> tuple[list[Page], set[object]]:
    """Pack windows into pages of shelves (level-oriented, order preserving).

    Returns the pages and the set of windows too wide for the work area; each of
    those sits alone on its own shelf and is later clamped by the caller.
    """
    break_before = set(force_row_before or ())
    page_break_before = set(force_page_before or ())
    pages: list[Page] = []
    too_wide: set[object] = set()
    page: Page = []
    shelf: Shelf = []
    shelf_width = 0

    def close_shelf() -> None:
        nonlocal shelf, shelf_width
        if shelf:
            page.append(shelf)
        shelf = []
        shelf_width = 0

    def close_page() -> None:
        nonlocal page
        close_shelf()
        if page:
            pages.append(page)
        page = []

    for window in order:
        width = max(1, int(rects[window].width))
        height = fit_height(window, rects, work)
        is_too_wide = width > int(work.width)
        if is_too_wide:
            too_wide.add(window)

        wraps = bool(shelf) and (shelf_width + gap + width) > int(work.width)
        starts_shelf = (
            window in break_before or window in page_break_before or is_too_wide or wraps
        )
        # A shelf takes the height of its tallest member, so appending a tall
        # window to a shorter shelf can push the page past the work height.
        # Such a window starts its own shelf (and page) instead of being
        # clamped off-centre later.
        if shelf and not starts_shelf:
            starts_shelf = page_height(page + [shelf + [window]], rects, work, gap) > int(work.height)

        if shelf and not starts_shelf:
            shelf.append(window)
            shelf_width += gap + width
            continue

        # Opening a new shelf: a page always accepts at least one shelf, and a
        # shelf starts a new page when it would not fit the current one -- or
        # when the caller demands a page break here.
        committed = page + ([shelf] if shelf else [])
        if committed and window in page_break_before:
            close_page()
            committed = []
        if committed and page_height(committed, rects, work, gap) + gap + height > int(work.height):
            close_page()
        close_shelf()
        shelf = [window]
        shelf_width = width
        if is_too_wide:
            close_shelf()

    close_page()
    return pages, too_wide


def position_pages(
    pages: list[Page],
    rects: dict[object, Rect],
    work: Rect,
    gap: int,
) -> tuple[dict[object, tuple[int, int]], list[list[object]]]:
    """Center each shelf horizontally and each page vertically in the work area."""
    placements: dict[object, tuple[int, int]] = {}
    page_layers: list[list[object]] = []

    for page in pages:
        y = int(work.y) + max(0, (int(work.height) - page_height(page, rects, work, gap)) // 2)
        layer: list[object] = []
        for shelf in page:
            height = shelf_height(shelf, rects, work)
            row_width = sum(max(1, int(rects[window].width)) for window in shelf) + gap * (
                len(shelf) - 1
            )
            x = int(work.x) + max(0, (int(work.width) - row_width) // 2)
            for window in shelf:
                placements[window] = (int(x), int(y))
                layer.append(window)
                x += max(1, int(rects[window].width)) + gap
            y += height + gap
        page_layers.append(layer)

    return placements, page_layers


def solve(
    order: list[object],
    rects: dict[object, Rect],
    work: Rect,
    gap: int,
    force_row_before: set[object] | None = None,
    force_page_before: set[object] | None = None,
) -> Layout:
    """Pack and position ``order`` -- the only entry point to the solver."""
    pages, too_wide = pack_pages(order, rects, work, gap, force_row_before, force_page_before)
    placements, page_layers = position_pages(pages, rects, work, gap)
    return Layout(
        pages=pages,
        page_layers=page_layers,
        placements=placements,
        too_wide=too_wide,
    )


def spatial_rows(
    windows: list[object],
    rects: dict[object, Rect],
    gap: int,
) -> list[list[object]]:
    """Group windows into spatial rows based on current top alignment.

    Rows are ordered top to bottom and each row left to right. The tolerance is
    deliberately tolerant of drag offsets but floored so one tiny outlier window
    cannot collapse the threshold and shatter every row.
    """
    if not windows:
        return []

    heights = sorted(max(1, int(rects[window].height)) for window in windows)
    median_height = heights[len(heights) // 2]
    row_tolerance = max(8, min(int(median_height // 3), max(12, int(gap * 2))))

    rows: list[Row] = []
    for window in sorted(windows, key=lambda item: (int(rects[item].top), int(rects[item].left))):
        top = int(rects[window].top)
        best: Row | None = None
        best_distance: int | None = None
        for row in rows:
            distance = abs(int(row.top) - top)
            if distance <= row_tolerance and (best_distance is None or distance < best_distance):
                best, best_distance = row, distance
        if best is None:
            rows.append(Row(top=top, items=[window]))
            continue
        best.items.append(window)
        best.top = round(sum(int(rects[w].top) for w in best.items) / float(len(best.items)))

    rows.sort(key=lambda row: int(row.top))
    return [sorted(row.items, key=lambda w: int(rects[w].centerx)) for row in rows]


def has_same_page_overlap(page_layers: list[list[object]], rects: dict[object, Rect]) -> bool:
    """True when two windows packed on the same page collide."""
    for layer in page_layers:
        for index, first in enumerate(layer):
            for second in layer[index + 1:]:
                if rects[first].colliderect(rects[second]):
                    return True
    return False


def has_illegal_cross_page_overlap(
    page_layers: list[list[object]],
    rects: dict[object, Rect],
    work: Rect,
    *,
    huge_window_allowance: bool,
) -> bool:
    """True when two windows on different pages collide illegally.

    Overlap across pages is how stacked pages present overflow, so it is
    expected. It is only tolerated when a window that sits alone on its page is
    involved: always for the arrange path (``huge_window_allowance`` false), and
    only when that lone window is huge (> 50 % of the work area) for the drop
    path, where a small stranded window overlapping another page is a defect.
    """
    alone = {id(layer[0]) for layer in page_layers if len(layer) == 1}
    if huge_window_allowance:
        area_limit = 0.5 * int(work.width) * int(work.height)
        exempt = {
            id(layer[0])
            for layer in page_layers
            if len(layer) == 1 and rects[layer[0]].width * rects[layer[0]].height > area_limit
        }
    else:
        exempt = alone

    for index, layer in enumerate(page_layers):
        for other in page_layers[index + 1:]:
            for first in layer:
                for second in other:
                    if not rects[first].colliderect(rects[second]):
                        continue
                    first_alone = id(first) in alone
                    second_alone = id(second) in alone
                    if not first_alone and not second_alone:
                        return True
                    if first_alone and not second_alone and id(first) not in exempt:
                        return True
                    if second_alone and not first_alone and id(second) not in exempt:
                        return True
    return False


def isolated_windows(page_layers: list[list[object]]) -> set[object]:
    """Windows that sit alone on their page."""
    return {layer[0] for layer in page_layers if len(layer) == 1}
