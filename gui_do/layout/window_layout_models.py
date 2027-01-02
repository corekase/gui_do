"""Window tiling records and tunables: the scene snapshot, row-geometry
records, the drop indicator and the shared animation-duration constants.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pygame import Rect

    from ..controls.chrome.window_control import WindowControl

WINDOW_TILING_ANIMATION_DURATION_SECONDS = 0.5
# Opening/closing re-solves the whole grid: a short tween keeps the overlap
# between a snapped new window and its gliding peers to a couple of frames.
WINDOW_TILING_VISIBILITY_ANIMATION_DURATION_SECONDS = 0.18
# Layout tweens are staggered slightly per window so they do not all reach the
# native/crisp settle frame together (one expensive rebuild frame on slower
# machines). The extra time is capped so a relayout still feels immediate.
WINDOW_TILING_ANIMATION_STAGGER_SECONDS = 0.02
WINDOW_TILING_ANIMATION_MAX_STAGGER_SECONDS = 0.08


@dataclass(frozen=True)
class _SceneSnapshot:
    """One traversal of the scene graph, shared by every layout helper."""

    windows: tuple[WindowControl, ...]
    chrome_top: int
    task_panel: Rect | None
    z_rank: dict[WindowControl, int]


@dataclass
class _DragRow:
    """One row's committed geometry: membership order, band extent, shared scale.

    Derived on demand, never stored: a row's band is the
    vertical extent of its members' drawn boxes (``band_top`` .. ``band_top + band_height``)
    and ``scale`` is the render zoom the row shares. Mixed member zooms (tween residue) report
    the lowest, because a row shares one scale.
    """

    members: list[WindowControl]
    band_top: int
    band_height: int
    scale: float


@dataclass
class _LocalRowEntry:
    """One final row of a row-local drag plan: its committed band, members and geometry.

    ``band`` is None for a row the gesture opens on demand; ``height`` and
    ``top`` are filled in as the plan is solved and stay None/unset until then.
    """

    band: _DragRow | None
    members: list[WindowControl]
    scale: float = 1.0
    height: int | None = None
    top: int = 0


@dataclass(frozen=True)
class DropIndicator:
    """Where the dragged window would land if the drag were released right now.

    ``kind`` is ``"slot"`` -- a join/reorder inside an existing row, where ``rect``
    is the window's own landing box (natural size scaled by the plan zoom, top-left
    anchored) -- or ``"row"``, a row the gesture opens, where ``rect`` is a thin
    work-area-width strip centred on the new row's band (``row_drop_indicator_height``
    thick, not the full band). Derived from the same plan the drop commits, so the
    hint can never disagree with the landing (see ``arrange_windows_during_drag``).

    ``inset_edge`` / ``inset_px`` sharpen the cue for the lateral-splice case: when
    the gesture pushed toward a work-area side (``"left"``/``"right"``) but the aimed
    row's centred strip leaves the landing box short of that side, the landing is
    inset by ``inset_px`` from it. The panel paints an emphasized outline plus a
    connector across the gap, so the shortfall reads as the intended landing instead
    of a missed target. ``None``/``0`` when the landing reaches the pushed side, or
    the gesture is not a lateral splice.
    """

    rect: Rect
    kind: str
    inset_edge: str | None = None
    inset_px: int = 0
