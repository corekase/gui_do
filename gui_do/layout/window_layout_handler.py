"""Window tiling for the ui framework.

Layout model
------------
* **Row model.** Windows are packed into rows (a new row opens when the next
  window does not fit the work-area width); rows stack from the work-area top
  separated by ``gap`` and never overlap. Each row scales its members by one
  shared factor (never above 1.0) until the strip fits the width, and shares one
  band so its titlebars align; a row's height is its tallest member at that
  scale. There are no pages or workspaces (LAY-035).
* **Canonical solve.** Open/close/visibility reflow re-solve every row with
  ``row_layout``: when the stack overflows the work area every row shrinks by
  the same factor rather than being dropped or redistributed (LAY-019). A row
  that would scale below ``min_zoom`` drains its own least-recently-focused
  member through the application's layout-drain closer (LAY-034); edge drops
  retry at ``drop_min_zoom`` before any drain (LAY-039).
* **Drag reactions are row-local.** A drag gesture reflows only the rows it
  touches: the dragged window reorders within its row (scale/band invariant),
  joins and rescales one destination row, or opens a new row live at an edge/gap
  aim. Rows are added and removed during the gesture (LAY-056); the vertical
  reaction is position-only -- rows below a changed band shift by the band delta
  and never rescale -- and windows outside the affected rows keep their
  committed rect and zoom byte-for-byte (LAY-019/057).
* **Edge gestures are border contact; the pointer owns the aim** (LAY-033): the
  dragged window's drawn border against the work-area border classifies the
  gesture -- left/right splice at the aimed row's ends, top/bottom open a row at
  that end once the window arrived at that edge during the drag. The logical
  mouse position aims the row, the within-row order (drawn centres) and the gap
  seam; the window's body centre is never consulted. A degenerate call without a
  pointer stands in the window's natural centre. The optional menu bar and task
  panel do not influence classification.
* **Commit parity.** The latched drag preview is the single source at release:
  the committed structure equals the previewed structure; session state and
  latches clear at commit. Repeating an unchanged drop is a fixed point (no
  tween restart).
* **Ordering.** The packing order is the scene order. Lowering a window moves it
  to the front of that order; a drop resolves an insertion anchor and splices
  the dragged window into the existing order, so peers keep their relative order.
* **Spaces.** Screen space is what the OS, pointer capture and cursor use;
  window space is the natural coordinates a window lays out in; ``display_rect``
  is the on-screen box (natural size x zoom). Every conversion goes through
  ``app/view_transform.py`` (``ViewTransform``) and the theme's graphics factory;
  nothing else may apply a zoom by hand.

Animation: drags/drops use ``WINDOW_TILING_ANIMATION_DURATION_SECONDS``; open and
close re-solves use the shorter visibility duration.
"""

from __future__ import annotations

from time import monotonic
from typing import TYPE_CHECKING

from .window_layout_drag import _WindowLayoutDragMixin
from .window_layout_geometry import _WindowLayoutGeometryMixin
from .window_layout_models import (
    WINDOW_TILING_ANIMATION_DURATION_SECONDS,
    WINDOW_TILING_ANIMATION_MAX_STAGGER_SECONDS,
    WINDOW_TILING_ANIMATION_STAGGER_SECONDS,
    WINDOW_TILING_VISIBILITY_ANIMATION_DURATION_SECONDS,
    DropIndicator,
)
from .window_layout_motion import _WindowLayoutMotionMixin
from .window_layout_planning import _WindowLayoutPlanningMixin
from .window_layout_rows import _WindowLayoutRowsMixin

if TYPE_CHECKING:
    from pygame import Rect

    from ..app.gui_application import GuiApplication
    from ..app.scene import Scene
    from ..controls.chrome.window_control import WindowControl


class WindowLayoutHandler(
    _WindowLayoutDragMixin,
    _WindowLayoutRowsMixin,
    _WindowLayoutPlanningMixin,
    _WindowLayoutMotionMixin,
    _WindowLayoutGeometryMixin,
):
    """Arrange window-like scene nodes into a non-overlapping row-model tiling.

    Windows are packed left-to-right into rows (shelves); when a row no longer
    fits the work-area width a new shelf opens below it, and rows stack from the
    work-area top separated by ``gap``. Each row scales its members by one shared
    factor (never above 1.0) until the strip fits, and shares one band so its
    titlebars align. Overflow is paid for by scaling and, below ``min_zoom``, by
    per-row eviction -- there are no pages or workspaces (LAY-035).

    Packing consumes window *sizes* only, never positions, so a plain re-tile is
    position independent and therefore idempotent. Windows tween to their
    computed targets unless an immediate move is requested. All public method
    signatures and the window attribute contract
    (``_window_tiling_target_rect`` / ``_window_tiling_animating``) are preserved
    so existing callers and visual transitions continue to work.
    """

    def __init__(self, app: GuiApplication, scene: Scene | None = None) -> None:
        self.app = app
        self.scene = scene
        self.enabled = False
        self._clock = monotonic
        self.animation_stagger_seconds: float = WINDOW_TILING_ANIMATION_STAGGER_SECONDS
        self.animation_stagger_max_seconds: float = (
            WINDOW_TILING_ANIMATION_MAX_STAGGER_SECONDS
        )
        self.gap = 16
        self.padding = 16
        #: Vertical padding of the insert-between-rows seam hit zone: the
        #: seam between two row bands is hit within ``upper_bottom - row_gap_hit_pad`` ..
        #: ``lower_top + row_gap_hit_pad``, so the gesture is hittable without aiming at the
        #: bare ``gap`` strip. Tunable without touching the classification code.
        #: The extension into a band is clamped by that band's height (see
        #: ``row_join_minimum_hit_height``) so short bands stay joinable.
        self.row_gap_hit_pad = 40
        #: Minimum vertical hit region (px) a row band keeps for the join gesture when the
        #: seam zones of its neighbouring rows would otherwise consume it. The seam hit
        #: extension into a band is clamped to
        #: ``min(row_gap_hit_pad, (band_height - this) // 2)``, so a short band (a small
        #: window alone in its row, e.g. the demo's Non-Menu window) stays joinable instead
        #: of turning every aim inside it into a row-opening seam gesture. Bands tall enough
        #: for the full pad are unaffected.
        self.row_join_minimum_hit_height = 32
        #: Vertical thickness (px) of a row drop pad: the ``"row"`` DropIndicator --
        #: the strip a row-opening gesture or the seam gap shows -- is painted as a
        #: thin work-width strip centred on the row's band instead of filling the
        #: whole band, so the window's landing box (``"slot"``) reads as the primary
        #: target. The seam hit zone itself is unchanged; only the painted hint
        #: thins. A rect already thinner than this is kept as-is (never inflated).
        self.row_drop_indicator_height = 24
        #: Hysteresis margin (px) for the vertical edge row-opening intent during a drag
        #: gesture (LAY-063): once the dragged window's drawn border reaches an edge's
        #: activation pad (arrival gate satisfied), the "open a row at that edge" intent is
        #: latched and persists while the border stays within ``pad + this margin`` of that
        #: edge, so small pointer oscillations near the classification boundary do not flip
        #: the drop hint between targets. A decisive move past the margin -- or contact with
        #: the opposite edge -- re-latches the intent.
        self.row_edge_release_margin = 48
        #: The row structure: an ordered list of rows, each a list of windows side by side.
        #: ``None`` means "not built yet" (the next layout derives it).
        self._row_rows: list[list[WindowControl]] | None = None
        #: Whether the work area avoids the task panel (shrinks above it).
        self.avoid_task_panel = True
        # Latched drag-preview slot (see ``arrange_windows_during_drag``).
        self._drag_preview_window: WindowControl | None = None
        self._drag_preview_plan: tuple | None = None
        self._drag_preview_rects: dict[WindowControl, Rect] | None = None
        self._drag_preview_rows: list[list[WindowControl]] | None = None
        #: The visual drop hint for the live gesture (see ``drag_drop_indicator``).
        self._drag_drop_indicator: DropIndicator | None = None
        #: The insert-between-rows seam zone ``(top, height)`` latched by the gap
        #: classification: the zone is the hit area, and the drop hint paints a thin
        #: strip centred on it (see ``row_drop_indicator_height``).
        self._drag_drop_gap_zone: tuple[int, int] | None = None
        #: The latched vertical edge intent (``"top"``/``"bottom"``) for the live drag
        #: gesture (LAY-063 hysteresis), or ``None`` when no edge is latched. Session-scoped:
        #: cleared when a fresh session is captured, when the gesture resets, and on commit.
        self._drag_edge_latch: str | None = None
        #: The lateral edge intent (``"left"``/``"right"``) classified on the current
        #: preview tick, or ``None`` when the gesture is not a lateral splice. Drives the
        #: drop hint's inset cue (see ``_latch_drag_drop_indicator``): a lateral splice
        #: whose landing box falls short of the pushed work-area side paints a connector
        #: across the gap. Session-scoped: cleared with the gesture.
        self._drag_lateral_edge: str | None = None
        # Committed positions captured when a drag session starts. The drop
        # commit resolves its slot against these, so preview positions cannot
        # move the resolved slot.
        self._drag_session_rects: dict[WindowControl, Rect] | None = None
        # Render zoom captured at drag start, restored by an undone preview.
        self._drag_session_zooms: dict[WindowControl, float] | None = None
        # Windows visible at the previous solve, for the visibility delta.
        self._last_visible_windows: set[WindowControl] = set()
        # Windows whose row was established by a show and that have not been
        # hidden since. They stay free from row preservation across visibility
        # reflows and drag/drop solves, so a later set change re-tiles them.
        self._recently_shown: set[WindowControl] = set()
        # Focus recency, oldest first: layout drain closes from the front.
        # (Never written today -- ``_record_focus`` is undefined; eviction falls
        # back to the row's first member. Recorded in the plan's observations,
        # out of scope.)
        self._focus_history: list[WindowControl] = []
        # Automatic drain: when a row's scale would fall below ``min_zoom``,
        # close its least-recently-focused member through the application's
        # layout-drain closer until the row fits (LAY-034/048).
        self.auto_drain_enabled: bool = True
        # Diagnostic placeholder: never updated by the row engine (MANUAL.md
        # still promises it; drift flagged for the ``manual`` skill).
        self.last_overflow: int = 0
        # Diagnostic placeholder: never updated by the row engine (MANUAL.md
        # still promises it; drift flagged for the ``manual`` skill).
        self.last_zoom: float = 1.0
        # The window the tiler resolves focus for (LAY-032): set by raise/drop
        # intent and the focus manager. It marks the drop target, not general UI
        # focus.
        self.focused_window: WindowControl | None = None
        # Configuration surface kept for compatibility; no longer read (the row
        # model has no focus-zoom mode).
        self.focus_zoom_enabled: bool = True
        # Master switch for scaling: when off, windows keep natural sizes and
        # overflow instead of shrinking.
        self.zoom_to_fit: bool = True
        # Lowest scale a row may be shrunk to. Below this the row drains its own
        # least-recently-focused member (LAY-034) -- no workspace pagination.
        self.min_zoom: float = 0.35
        # Edge drops may shrink peers further than normal tiling before they are
        # allowed to drain windows: a top/bottom drop constrains the arrangement
        # much more than a raise, and shrinking is less destructive than closing.
        self.drop_min_zoom: float = 0.15

    def initialize_window_positions(self) -> None:
        if not self.enabled:
            return
        self.arrange_windows(immediate=True)

    def set_enabled(self, enabled: bool, relayout: bool = True) -> None:
        self.enabled = bool(enabled)
        if relayout and self.enabled:
            self.arrange_windows()

    def configure(
        self,
        *,
        gap: int | None = None,
        padding: int | None = None,
        avoid_task_panel: bool | None = None,
        focus_zoom_enabled: bool | None = None,
        auto_drain_enabled: bool | None = None,
        relayout: bool = True,
    ) -> None:
        if gap is not None:
            self.gap = max(0, int(gap))
        if padding is not None:
            self.padding = max(0, int(padding))
        if avoid_task_panel is not None:
            self.avoid_task_panel = bool(avoid_task_panel)
        if focus_zoom_enabled is not None:
            self.focus_zoom_enabled = bool(focus_zoom_enabled)
        if auto_drain_enabled is not None:
            self.auto_drain_enabled = bool(auto_drain_enabled)
        if relayout and self.enabled:
            self.arrange_windows()
