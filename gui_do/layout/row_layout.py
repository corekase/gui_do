"""Row layout: an ordered list of rows, each a strip of side-by-side windows.

This is the replacement for the shelf-packing solver. The rules are deliberately few:

* a row scales its members until the strip fits the work-area width;
* a row's height is its tallest member at that scale, and rows stack from the top;
* if the stacked height overflows, every row shrinks by the same factor;
* a row that would scale below ``min_zoom`` drains its least-recently focused member and retries;
* a row with no members is removed.

Nothing here knows about scenes, animations or chrome. It turns rows into rects and zooms.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from pygame import Rect


Rows = Sequence[Sequence[object]]


def _clean(rows: Rows) -> list[list[object]]:
    """Drop empty rows: a row exists only while it holds at least one window."""
    return [list(row) for row in rows if len(row) > 0]


def row_scale(
    row: Iterable[object],
    sizes: Mapping[object, tuple[int, int]],
    available_width: int,
    gap: int,
) -> float:
    """The scale that makes *row* fit *available_width*, never above 1."""
    members = [member for member in row]
    if not members:
        return 1.0
    total = sum(max(1, int(sizes.get(member, (1, 1))[0])) for member in members)
    gaps = max(0, int(gap)) * (len(members) - 1)
    room = float(int(available_width) - gaps)
    if room <= 0.0 or total <= 0:
        return 0.0
    return min(1.0, room / float(total))


def _oldest(row: list[object], recency: Mapping[object, int] | None) -> object:
    """The least-recently focused member of *row* (first in row when no recency is known)."""
    if not recency:
        return row[0]
    return min(row, key=lambda member: int(recency.get(member, 0)))


def layout_rows(
    rows: Rows,
    sizes: Mapping[object, tuple[int, int]],
    work: Rect,
    *,
    gap: int = 0,
    min_zoom: float = 0.0,
    recency: Mapping[object, int] | None = None,
) -> tuple[dict[object, Rect], dict[object, float], list[list[object]], list[object]]:
    """Lay *rows* out inside *work*.

    Returns ``(rects, zooms, rows, evicted)``. ``evicted`` lists the windows dropped for being
    below the zoom minimum; ``rows`` is the surviving structure, so the caller can store it back.
    """
    gap = max(0, int(gap))
    cleaned = _clean(rows)
    evicted: list[object] = []
    # Per-row eviction: only the offending row gives anything up, and only until it fits.
    while True:
        overflow_row = None
        scale = 0.0
        for row in cleaned:
            scale = row_scale(row, sizes, int(work.width), gap)
            if scale < float(min_zoom) and len(row) > 1:
                overflow_row = row
                break
        if overflow_row is None:
            break
        victim = _oldest(overflow_row, recency)
        overflow_row.remove(victim)
        evicted.append(victim)
    cleaned = _clean(cleaned)
    if not cleaned:
        return {}, {}, [], evicted

    scales = [row_scale(row, sizes, int(work.width), gap) for row in cleaned]
    heights: list[int] = []
    for row, row_scale_value in zip(cleaned, scales):
        tallest = max(
            max(1, int(sizes.get(member, (1, 1))[1])) * row_scale_value for member in row
        )
        heights.append(max(1, round(tallest)))
    total_height = sum(heights) + gap * max(0, len(heights) - 1)
    if total_height > int(work.height) and total_height > 0:
        # Vertical overflow shrinks every row by the same factor: no row is pushed out of the
        # work area, and no row is redistributed at another row's expense.
        factor = float(int(work.height) - gap * max(0, len(heights) - 1)) / float(
            sum(heights)
        )
        factor = max(0.0, min(1.0, factor))
        scales = [value * factor for value in scales]
        heights = [max(1, round(height * factor)) for height in heights]

    rects: dict[object, Rect] = {}
    zooms: dict[object, float] = {}
    row_top = int(work.top)
    for row, row_scale_value, row_height in zip(cleaned, scales, heights):
        widths = [max(1, int(sizes.get(member, (1, 1))[0])) for member in row]
        drawn = [max(1, round(width * row_scale_value)) for width in widths]
        strip_width = sum(drawn) + gap * max(0, len(drawn) - 1)
        # Centre the strip: a row narrower than the work area reads as one thing, centred.
        cursor = int(work.left) + max(0, (int(work.width) - strip_width) // 2)
        for index, member in enumerate(row):
            natural_w = widths[index]
            natural_h = max(1, int(sizes.get(member, (1, 1))[1]))
            drawn_h = max(1, round(natural_h * row_scale_value))
            rects[member] = Rect(
                cursor,
                row_top + max(0, (row_height - drawn_h) // 2),
                natural_w,
                natural_h,
            )
            zooms[member] = float(row_scale_value)
            cursor += drawn[index] + gap
        row_top += row_height + gap
    return rects, zooms, cleaned, evicted


def insert_in_row(rows: Rows, window: object, row_index: int, position: int | None = None) -> list[list[object]]:
    """Insert *window* into an existing row (appended unless a position is given)."""
    cleaned = _clean(rows)
    if not cleaned:
        return [[window]]
    index = max(0, min(int(row_index), len(cleaned) - 1))
    row = cleaned[index]
    at = len(row) if position is None else max(0, min(int(position), len(row)))
    row.insert(at, window)
    return cleaned


def add_row(rows: Rows, window: object, *, at_top: bool) -> list[list[object]]:
    """Create a new row holding *window* at the top or the bottom of the layout."""
    cleaned = _clean(rows)
    if at_top:
        return [[window]] + cleaned
    return cleaned + [[window]]


def remove_window(rows: Rows, window: object) -> list[list[object]]:
    """Remove *window*; a row left empty disappears."""
    cleaned = []
    for row in _clean(rows):
        remaining = [member for member in row if member is not window]
        if remaining:
            cleaned.append(remaining)
    return cleaned


def row_of(rows: Rows, window: object) -> int | None:
    """Index of the row holding *window*, or ``None``."""
    for index, row in enumerate(_clean(rows)):
        if any(member is window for member in row):
            return index
    return None
