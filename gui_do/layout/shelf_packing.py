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
  a new page when the shelf it would start cannot fit the work height;
* after greedy packing, rows with no explicit break are rebalanced toward a
  square-ish grid: row counts differ by at most one and the row count is the
  closest square-root layout that still fits.

Packing consumes sizes only, so a solve is position independent: repeating it
with the same order, sizes and work area reproduces the same layout.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from math import isqrt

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
    overflow: int = 0
    zoom: float = 1.0
    sizes: dict[object, tuple[int, int]] = field(default_factory=dict)
    # Per-window render zoom (``1.0`` = natural). Empty means "use ``zoom`` for
    # every window" -- the uniform fit model. The focused solve fills this so
    # the focused window stays at 100% while its peers shrink to fit.
    zooms: dict[object, float] = field(default_factory=dict)
    workspaces: list[list[Shelf]] = field(default_factory=list)
    workspace_index: int = 0
    workspace_of: dict[object, int] = field(default_factory=dict)

    @property
    def workspace_count(self) -> int:
        return len(self.workspaces) or 1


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


def balance_rows(
    page: Page,
    rects: dict[object, Rect],
    work: Rect,
    gap: int,
    *,
    target_rows: int | None = None,
    strict: bool = False,
) -> Page | None:
    """Redistribute a page's windows into rows with near-equal counts.

    The greedy shelf pack decides how many rows are needed from widths. This
    pass keeps the window order but may use more rows (up to ``target_rows``)
    so counts differ by at most one, provided the balanced rows still fit the
    work area. In non-strict mode the greedy rows are returned unchanged;
    strict mode returns ``None`` so the caller can retry at a smaller scale.
    """
    if not page:
        return page
    total = sum(len(row) for row in page)
    if total < 1:
        return page
    flat = [window for row in page for window in row]
    if any(max(1, int(rects[window].width)) > int(work.width) for window in flat):
        return None if strict else page

    desired_rows = len(page)
    if target_rows is not None:
        desired_rows = max(len(page), min(int(target_rows), total))
    stop_rows = desired_rows if strict else len(page)
    for row_count in range(desired_rows, stop_rows - 1, -1):
        base, remainder = divmod(total, row_count)
        target_counts = [
            base + (1 if index < remainder else 0) for index in range(row_count)
        ]
        balanced: Page = []
        index = 0
        valid = True
        for count in target_counts:
            row = flat[index : index + count]
            index += count
            if not row or row_width(row, rects, gap) > int(work.width):
                valid = False
                break
            balanced.append(row)
        if not valid:
            continue
        if grid_height(balanced, rects, gap) > int(work.height):
            continue
        return balanced
    return None if strict else page


def pack_pages(
    order: list[object],
    rects: dict[object, Rect],
    work: Rect,
    gap: int,
    force_row_before: set[object] | None = None,
    *,
    balance_counts: bool = True,
    balance_strict: bool = False,
) -> tuple[list[Page], set[object]]:
    """Pack windows into pages of shelves (level-oriented, order preserving).

    Returns the pages and the set of windows too wide for the work area; each of
    those sits alone on its own shelf and is later clamped by the caller.
    Rows are rebalanced by count when no explicit row break was requested and
    ``balance_counts`` is true. ``balance_strict`` makes a square-ish balanced
    split mandatory so a focused solver can lower its scale until it fits.
    """
    break_before = set(force_row_before or ())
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
        is_too_wide = width > int(work.width)
        if is_too_wide:
            too_wide.add(window)

        wraps = bool(shelf) and (shelf_width + gap + width) > int(work.width)
        starts_shelf = window in break_before or is_too_wide or wraps

        if shelf and not starts_shelf:
            shelf.append(window)
            shelf_width += gap + width
            continue

        close_shelf()
        shelf = [window]
        shelf_width = width
        if is_too_wide:
            close_shelf()

    close_page()
    if balance_counts and not break_before:
        balanced_pages: list[Page] = []
        for page in pages:
            total = sum(len(row) for row in page)
            result = balance_rows(
                page,
                rects,
                work,
                gap,
                target_rows=max(len(page), isqrt(max(0, total - 1)) + 1),
                strict=balance_strict,
            )
            if result is None:
                if balance_strict:
                    return [], too_wide
                result = page
            balanced_pages.append(result)
        pages = balanced_pages
    return pages, too_wide


def row_width(row: Shelf, rects: dict[object, Rect], gap: int) -> int:
    if not row:
        return 0
    return sum(max(1, int(rects[window].width)) for window in row) + gap * (len(row) - 1)


def row_height(row: Shelf, rects: dict[object, Rect]) -> int:
    if not row:
        return 0
    return max(max(1, int(rects[window].height)) for window in row)


def grid_height(rows: list[Shelf], rects: dict[object, Rect], gap: int = 0) -> int:
    if not rows:
        return 0
    return sum(row_height(row, rects) for row in rows) + gap * (len(rows) - 1)


def position_rows(
    rows: list[Shelf],
    rects: dict[object, Rect],
    work: Rect,
    gap: int,
) -> tuple[dict[object, tuple[int, int]], list[object]]:
    """Center each row horizontally and the grid vertically inside the work area."""
    placements: dict[object, tuple[int, int]] = {}
    total = grid_height(rows, rects, gap)
    if total <= int(work.height):
        y = int(work.y) + (int(work.height) - total) // 2
    else:
        y = int(work.y)
    layer: list[object] = []
    for row in rows:
        height = row_height(row, rects)
        width = row_width(row, rects, gap)
        x = int(work.x) + max(0, (int(work.width) - width) // 2)
        for window in row:
            placements[window] = (int(x), int(y))
            layer.append(window)
            x += max(1, int(rects[window].width)) + gap
        y += height + gap
    return placements, layer


def group_rows_by_membership(
    rows: list[Shelf],
    membership: dict[object, int] | None,
    active: int,
    rects: dict[object, Rect],
    work: Rect,
    gap: int,
    min_zoom: float,
) -> list[list[Shelf]]:
    """Assign rows to workspaces, keeping each window's existing membership.

    New rows (no member with a workspace) join the active workspace. A workspace
    whose natural height would need a zoom below ``min_zoom`` sheds its last row
    into a fresh workspace until it fits, so membership only changes when a
    workspace genuinely overflows.
    """
    # If the whole set fits one workspace at a usable zoom, it IS one workspace:
    # persisted per-window membership must not keep a phantom second page alive
    # (windows then sat in two grids and overlapped on screen).
    total_height = grid_height(rows, rects, gap)
    if total_height > 0 and min(1.0, int(work.height) / total_height) >= min_zoom:
        return [list(rows)]

    membership = membership or {}
    groups: dict[int, list[Shelf]] = {}
    for row in rows:
        # A row joins the workspace most of its windows already belong to: taking
        # the first member's workspace let a single moved window drag the row (and
        # its workspace index) away from its peers.
        votes = Counter(int(membership[w]) for w in row if w in membership)
        workspace = votes.most_common(1)[0][0] if votes else int(active)
        groups.setdefault(workspace, []).append(row)

    while True:
        overflowed = None
        for workspace in sorted(groups):
            group = groups[workspace]
            if len(group) <= 1:
                continue
            total = grid_height(group, rects, gap)
            if total <= 0:
                continue
            if min(1.0, int(work.height) / total) < min_zoom:
                overflowed = workspace
                break
        if overflowed is None:
            break
        carried = groups[overflowed].pop()
        target = max(groups) + 1
        groups.setdefault(target, []).insert(0, carried)
    return [groups[key] for key in sorted(groups) if groups[key]]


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


def fit_group(
    rows: list[Shelf],
    rects: dict[object, Rect],
    work: Rect,
    gap: int,
) -> tuple[dict[object, tuple[int, int]], dict[object, tuple[int, int]], float]:
    """Position one workspace's rows and uniformly zoom it down to fit."""
    placements, _layer = position_rows(rows, rects, work, gap)
    sizes = {
        window: (max(1, int(rects[window].width)), max(1, int(rects[window].height)))
        for window in placements
    }
    if not placements:
        return placements, sizes, 1.0

    left = min(x for x, _y in placements.values())
    top = min(y for _x, y in placements.values())
    grid_right = max(x + sizes[window][0] for window, (x, _y) in placements.items())
    grid_bottom = max(y + sizes[window][1] for window, (_x, y) in placements.items())
    grid_width = max(1, grid_right - left)
    grid_height_value = max(1, grid_bottom - top)

    zoom = min(1.0, int(work.width) / grid_width, int(work.height) / grid_height_value)
    if zoom < 1.0:
        scaled_width = max(1, round(grid_width * zoom))
        scaled_height = max(1, round(grid_height_value * zoom))
        origin_x = int(work.x) + (int(work.width) - scaled_width) // 2
        origin_y = int(work.y) + (int(work.height) - scaled_height) // 2
        placements = {
            window: (
                origin_x + round((x - left) * zoom),
                origin_y + round((y - top) * zoom),
            )
            for window, (x, y) in placements.items()
        }
        sizes = {
            window: (max(1, round(w * zoom)), max(1, round(h * zoom)))
            for window, (w, h) in sizes.items()
        }
    return placements, sizes, zoom


def solve(
    order: list[object],
    rects: dict[object, Rect],
    work: Rect,
    gap: int,
    force_row_before: set[object] | None = None,
    *,
    workspace_index: int = 0,
    min_zoom: float = 0.5,
    membership: dict[object, int] | None = None,
    balance_counts: bool = True,
) -> Layout:
    """Pack and position ``order`` -- the only entry point to the solver.

    Rows are laid out at natural sizes and split into fitted workspaces when a
    single grid would have to zoom below ``min_zoom``; the selected workspace is
    then placed and, if it still does not fit, uniformly scaled (never up).
    """
    pages, too_wide = pack_pages(
        order,
        rects,
        work,
        gap,
        force_row_before,
        balance_counts=balance_counts,
    )
    rows = pages[0] if pages else []
    workspaces = group_rows_by_membership(
        rows, membership, workspace_index, rects, work, gap, min_zoom
    )
    index = 0 if not workspaces else max(0, min(int(workspace_index), len(workspaces) - 1))
    current = workspaces[index] if workspaces else []

    placements: dict[object, tuple[int, int]] = {}
    sizes: dict[object, tuple[int, int]] = {}
    layers: list[list[object]] = []
    current_scale = 1.0
    for group_index, group in enumerate(workspaces or [[]]):
        group_placements, group_sizes, group_scale = fit_group(group, rects, work, gap)
        if group_index == index:
            placements = group_placements
            sizes = group_sizes
            layers = [[window for row in group for window in row]]
            current_scale = group_scale
        else:
            # Off-workspace windows still get a real rect (their own workspace's
            # fitted grid); workspaces overlap each other by design.
            placements.update(group_placements)
            sizes.update(group_sizes)

    workspace_of = {
        window: group_index
        for group_index, group in enumerate(workspaces)
        for row in group
        for window in row
    }
    if not placements:
        return Layout(
            [current],
            [[]],
            placements,
            too_wide,
            sizes=sizes,
            zooms={},
            workspaces=workspaces,
            workspace_index=index,
            workspace_of=workspace_of,
        )

    current_right = max(
        (placements[window][0] + sizes[window][0] for row in current for window in row),
        default=int(work.left),
    )
    current_bottom = max(
        (placements[window][1] + sizes[window][1] for row in current for window in row),
        default=int(work.top),
    )
    overflow = max(0, current_bottom - int(work.bottom), current_right - int(work.right))
    return Layout(
        pages=[current],
        page_layers=layers,
        placements=placements,
        too_wide=too_wide,
        overflow=overflow,
        zoom=current_scale,
        sizes=sizes,
        zooms={window: float(current_scale) for window in placements},
        workspaces=workspaces,
        workspace_index=index,
        workspace_of=workspace_of,
    )


def _focus_layout_result(
    work: Rect,
    focused_window: object,
    placements: dict[object, tuple[int, int]],
    sizes: dict[object, tuple[int, int]],
    scale: float,
    rows: list[Shelf],
    too_wide: set[object],
    page_order: list[object] | None = None,
) -> Layout:
    """Assemble a focused solve's result from a concrete arrangement.

    ``page_order`` is the layer order used for z-order bookkeeping; arrangements
    that are not read in packing order (the column) pass the incoming scene order
    so the solve never restacks windows the user did not raise.
    """
    if page_order is not None:
        layer = list(page_order)
    else:
        layer = [window for row in rows for window in row]
    zooms = {window: (1.0 if window is focused_window else float(scale)) for window in placements}
    right = max(placements[window][0] + sizes[window][0] for window in placements)
    bottom = max(placements[window][1] + sizes[window][1] for window in placements)
    overflow = max(0, bottom - int(work.bottom), right - int(work.right))
    return Layout(
        pages=[rows],
        page_layers=[layer],
        placements=placements,
        too_wide=too_wide,
        overflow=overflow,
        zoom=float(scale),
        sizes=sizes,
        zooms=zooms,
        workspaces=[rows],
        workspace_index=0,
        workspace_of={window: 0 for window in placements},
    )


def _solve_focus_shelves(
    order: list[object],
    natural: dict[object, tuple[int, int]],
    work: Rect,
    gap: int,
    focused_window: object,
    force_row_before: set[object] | None,
    min_zoom: float,
    scale_iterations: int,
    balance_counts: bool = True,
) -> Layout | None:
    """Focused candidate A: peers packed in shelves (rows) around the main window."""

    def scaled_rects(scale: float) -> dict[object, Rect]:
        result: dict[object, Rect] = {}
        for window in order:
            width, height = natural[window]
            if window is focused_window:
                result[window] = Rect(0, 0, width, height)
            else:
                result[window] = Rect(
                    0,
                    0,
                    max(1, round(width * scale)),
                    max(1, round(height * scale)),
                )
        return result

    def pack(
        scale: float, *, strict: bool = True
    ) -> tuple[dict[object, Rect], list[Shelf], set[object]]:
        sized = scaled_rects(scale)
        pages, too_wide = pack_pages(
            order,
            sized,
            work,
            gap,
            force_row_before,
            balance_counts=balance_counts,
            balance_strict=strict,
        )
        return sized, (pages[0] if pages else []), too_wide

    def fits(scale: float, *, strict: bool = True) -> bool:
        sized, rows, too_wide = pack(scale, strict=strict)
        if too_wide or not rows:
            return False
        if any(row_width(row, sized, gap) > int(work.width) for row in rows):
            return False
        return grid_height(rows, sized, gap) <= int(work.height)

    def find_scale(strict: bool) -> float | None:
        scale = 1.0
        if fits(scale, strict=strict):
            return scale
        low = float(max(0.0, min(1.0, float(min_zoom))))
        if not fits(low, strict=strict):
            return None
        high = 1.0
        steps = max(1, int(scale_iterations))
        for _ in range(steps):
            mid = (low + high) / 2.0
            if fits(mid, strict=strict):
                low = mid
            else:
                high = mid
        return low

    strict_scale = find_scale(True)
    strict = strict_scale is not None
    scale = strict_scale if strict else find_scale(False)
    if scale is None:
        return None

    sized, rows, too_wide = pack(scale, strict=strict)
    placements, _layer = position_rows(rows, sized, work, gap)
    if not placements:
        return None
    sizes = {window: (int(sized[window].width), int(sized[window].height)) for window in placements}
    return _focus_layout_result(work, focused_window, placements, sizes, scale, rows, too_wide)


def _solve_focus_column(
    order: list[object],
    natural: dict[object, tuple[int, int]],
    work: Rect,
    gap: int,
    focused_window: object,
    min_zoom: float,
) -> Layout | None:
    """Focused candidate B: main window beside a vertically stacked peer column.

    Rows alone are width-hungry: a wide main window plus any peer forces a second
    row, and the extra height then forces the whole tab down. A column uses the
    free height instead, so a large window keeps its full width and peers stack
    beside it at whatever scale fits.
    """
    main_w, main_h = natural[focused_window]
    if main_w > int(work.width) or main_h > int(work.height):
        return None

    peers = [window for window in order if window is not focused_window]
    if not peers:
        return None
    column_w = int(work.width) - main_w - int(gap)
    if column_w <= 0:
        return None

    widest = max(natural[window][0] for window in peers)
    total_peer_height = sum(natural[window][1] for window in peers)
    total_gap = int(gap) * (len(peers) - 1)
    if widest <= 0 or total_peer_height <= 0:
        return None

    scale = min(
        1.0,
        (column_w - 0.5) / float(widest),
        (int(work.height) - total_gap) / float(total_peer_height),
    )
    if scale <= 0.0:
        return None

    # Compensate rounding so the stacked column never spills by a pixel.
    for _ in range(6):
        peer_sizes = {
            window: (
                max(1, round(natural[window][0] * scale)),
                max(1, round(natural[window][1] * scale)),
            )
            for window in peers
        }
        stacked = sum(size[1] for size in peer_sizes.values()) + total_gap
        widest_px = max(size[0] for size in peer_sizes.values())
        if stacked <= int(work.height) and widest_px <= column_w:
            break
        if stacked > int(work.height) and stacked > 0:
            scale *= (int(work.height) - total_gap) / float(stacked)
        if widest_px > column_w and widest_px > 0:
            scale *= column_w / float(widest_px)
        if scale <= 0.0:
            return None
    else:
        return None

    if scale + 1e-9 < float(min_zoom):
        return None

    placements: dict[object, tuple[int, int]] = {}
    sizes: dict[object, tuple[int, int]] = {}
    # Center the whole main+column block, not just the column in the leftover
    # width. Otherwise a narrow main window sits on the left padding and a much
    # wider peer column starts far to its right, leaving a conspicuous gap.
    column_span = max(size[0] for size in peer_sizes.values())
    block_width = main_w + int(gap) + int(column_span)
    block_left = int(work.x) + max(0, (int(work.width) - int(block_width)) // 2)
    placements[focused_window] = (
        int(block_left),
        int(work.y) + max(0, (int(work.height) - main_h) // 2),
    )
    sizes[focused_window] = (main_w, main_h)

    column_left = int(block_left) + main_w + int(gap)
    column_height = sum(size[1] for size in peer_sizes.values()) + total_gap
    y = int(work.y) + max(0, (int(work.height) - column_height) // 2)
    rows: list[Shelf] = [[focused_window]]
    for window in peers:
        width, height = peer_sizes[window]
        placements[window] = (column_left + max(0, (int(column_span) - width) // 2), y)
        sizes[window] = (width, height)
        rows.append([window])
        y += height + int(gap)

    return _focus_layout_result(
        work, focused_window, placements, sizes, scale, rows, set(), page_order=order
    )


def solve_focus(
    order: list[object],
    rects: dict[object, Rect],
    work: Rect,
    gap: int,
    focused_window: object,
    force_row_before: set[object] | None = None,
    *,
    min_zoom: float = 0.5,
    scale_iterations: int = 16,
    allow_column: bool = True,
    balance_counts: bool = True,
) -> Layout | None:
    """Pack with the focused window at 100% and its peers scaled to fit.

    Rows are preferred whenever they fit at or above ``min_zoom``. The
    main-plus-column arrangement is only a fallback for sets whose rows would
    force peers below that floor (it keeps a wide main window beside a stacked
    peer column).

    Returns ``None`` when neither arrangement can keep the focused window whole
    with peers at or above ``min_zoom``; the caller then falls back to the
    uniform zoom / workspace solve.
    """
    members = set(order)
    if focused_window not in members or len(order) < 2:
        return None

    natural: dict[object, tuple[int, int]] = {
        window: (max(1, int(rects[window].width)), max(1, int(rects[window].height)))
        for window in order
    }

    shelves = _solve_focus_shelves(
        order,
        natural,
        work,
        gap,
        focused_window,
        force_row_before,
        min_zoom,
        scale_iterations,
        balance_counts=balance_counts,
    )
    if shelves is not None:
        # Rows are the preferred focused arrangement whenever they can fit.
        # The main-plus-column candidate exists only as a fallback for sets that
        # cannot be packed into rows at or above ``min_zoom``.
        return shelves
    if allow_column:
        column = _solve_focus_column(order, natural, work, gap, focused_window, min_zoom)
        if column is not None:
            return column
    return None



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
