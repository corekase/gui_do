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

import contextlib
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from time import monotonic
from typing import TYPE_CHECKING

from pygame import Rect

from .row_layout import _oldest, layout_rows, row_scale

if TYPE_CHECKING:
    from ..app.gui_application import GuiApplication
    from ..app.scene import Scene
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


class WindowLayoutHandler:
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

    # ------------------------------------------------------------------
    # Scene traversal / window discovery
    # ------------------------------------------------------------------
    def _bound_scene(self) -> Scene:
        if self.scene is not None:
            return self.scene
        return self.app.scene

    def _scene_snapshot(self) -> _SceneSnapshot:
        """Capture one breadth-first traversal of the scene graph.

        Windows keep graph order (parents before children, siblings in list
        order) -- that order *is* the layout's registration order. The same pass
        collects the top chrome edge (a visible, enabled menu strip) and the
        first visible task panel, so no helper re-walks the graph.
        """
        windows: list[WindowControl] = []
        chrome_top = 0
        task_panel: Rect | None = None
        queue: deque = deque(getattr(self._bound_scene(), "nodes", ()))
        while queue:
            node = queue.popleft()
            queue.extend(getattr(node, "children", ()))

            if bool(node.is_window()) and bool(
                getattr(node, "participates_in_tiling", True)
            ):
                # A window may opt out of tiling (a floating palette, a test window): it stays
                # where it is and takes no part in the layout, so it cannot squeeze its peers.
                windows.append(node)

            if (
                type(node).__name__ == "MenuStripControl"
                and bool(getattr(node, "visible", False))
                and bool(getattr(node, "enabled", False))
            ):
                chrome_top = max(chrome_top, int(getattr(node, "rect", Rect(0, 0, 0, 0)).bottom))

            if task_panel is None and bool(getattr(node, "visible", False)):
                is_task_panel = getattr(node, "is_task_panel", None)
                if callable(is_task_panel):
                    # A chrome probe must never break layout; any failure means
                    # "this node is not the task panel".
                    with contextlib.suppress(Exception):
                        if node.is_task_panel():
                            task_panel = Rect(getattr(node, "rect", Rect(0, 0, 0, 0)))

        return _SceneSnapshot(
            windows=tuple(windows),
            chrome_top=int(chrome_top),
            task_panel=task_panel,
            z_rank={window: index for index, window in enumerate(windows)},
        )

    # ------------------------------------------------------------------
    # Window order (scene-graph traversal order)
    # ------------------------------------------------------------------
    def _ordered_windows(
        self, include_hidden: bool, snapshot: _SceneSnapshot | None = None
    ) -> list[WindowControl]:
        """Layout members in scene (z) order — the layout order *is* the z-order.

        Pages are overflow layers derived from this single order, so a page holds
        a contiguous band of the stack and later pages draw in front.
        """
        windows = list(snapshot.windows) if snapshot is not None else list(self._scene_snapshot().windows)
        if include_hidden:
            return windows
        return [window for window in windows if getattr(window, "visible", False)]

    def _visible_windows(self) -> list[WindowControl]:
        """Visible windows in scene (z) order — the stacking order."""
        return [
            window
            for window in self._scene_snapshot().windows
            if getattr(window, "visible", False)
        ]

    def visible_windows_snapshot(self) -> tuple[WindowControl, ...]:
        """Return visible windows in scene-graph order."""
        return tuple(self._visible_windows())

    # ------------------------------------------------------------------
    # Focused (main) window resolution
    # ------------------------------------------------------------------
    def _chrome_scale(self) -> float:
        """The session's display scale -- tiler chrome metrics are design pixels.

        The work-area padding, row gap and the seam/edge gesture pads are authored
        in design pixels; on a scaled session they must resolve with the theme's
        display scale or the layout and gesture reach shrink relatively (the
        insert-row hint painted at half size and settled at the wrong offset).
        Stub apps without a theme (test fixtures) read 1.0 -- identity, so the
        byte-identical layout the tiler tests pin is unchanged.
        """
        theme = getattr(getattr(self, "app", None), "theme", None)
        scale = getattr(theme, "display_scale", 1.0)
        return float(scale) if isinstance(scale, (int, float)) else 1.0

    def _chrome(self, metric: int) -> int:
        """Resolve a design-pixel chrome metric for the session's display scale."""
        return round(float(metric) * self._chrome_scale())

    def _work_area_rect(self, snapshot: _SceneSnapshot | None = None) -> Rect:
        if snapshot is None:
            snapshot = self._scene_snapshot()
        bounded_area_rect = getattr(self.app, "bounded_area_rect", None)
        if callable(bounded_area_rect):
            rect = Rect(bounded_area_rect())
        else:
            rect = self._work_area_rect_without_bounds(snapshot)
        rect.inflate_ip(-(self._chrome(self.padding) * 2), -(self._chrome(self.padding) * 2))
        return rect

    def _work_area_rect_without_bounds(self, snapshot: _SceneSnapshot) -> Rect:
        """Fallback work area for environments without ``bounded_area_rect``."""
        rect = Rect(self.app.surface.get_rect())
        if snapshot.chrome_top > int(rect.top):
            rect.top = int(snapshot.chrome_top)
        panel = snapshot.task_panel
        if self.avoid_task_panel and panel is not None and panel.top < rect.bottom:
            rect.height = max(0, panel.top - rect.top)
        return rect

    # ------------------------------------------------------------------
    # Clamping
    # ------------------------------------------------------------------
    def _fallback_clamp_target(
        self,
        window: WindowControl,
        target_x: int,
        target_y: int,
        snapshot: _SceneSnapshot | None = None,
    ) -> tuple[int, int]:
        if snapshot is None:
            snapshot = self._scene_snapshot()
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        surface = getattr(self.app, "surface", None)
        if surface is None:
            return (int(target_x), int(target_y))

        screen_rect = surface.get_rect()
        min_left = int(screen_rect.left)
        max_left = int(screen_rect.right - rect.width)
        top_limit = max(int(screen_rect.top), int(snapshot.chrome_top))
        max_top = int(screen_rect.bottom - rect.height)

        clamped_x = int(target_x)
        clamped_y = int(target_y)
        clamped_x = min_left if max_left < min_left else max(min_left, min(clamped_x, max_left))
        clamped_y = top_limit if max_top < top_limit else max(top_limit, min(clamped_y, max_top))
        return (int(clamped_x), int(clamped_y))

    def _clamp_target(
        self,
        window: WindowControl,
        target_x: int,
        target_y: int,
        snapshot: _SceneSnapshot | None = None,
    ) -> tuple[int, int]:
        parent = getattr(window, "parent", None)
        clamp_fn = getattr(parent, "_clamp_window_drag_target", None)
        if callable(clamp_fn):
            # The parent owns the real draggable bounds; if it cannot answer,
            # fall back to the screen clamp below.
            with contextlib.suppress(Exception):
                x, y = clamp_fn(window, int(target_x), int(target_y), self.app)
                return (int(x), int(y))
        return self._fallback_clamp_target(window, int(target_x), int(target_y), snapshot)

    # ------------------------------------------------------------------
    # Window measurement, reference position, motion
    # ------------------------------------------------------------------
    def _animate_window_to(
        self, window: WindowControl, target_x: int, target_y: int, *, duration: float
    ) -> None:
        current = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        start_x, start_y = int(current.x), int(current.y)
        end_x, end_y = int(target_x), int(target_y)
        if (start_x, start_y) == (end_x, end_y):
            window._window_tiling_animating = False
            return

        tweens = getattr(self.app, "tweens", None)
        if duration <= 0.0 or tweens is None or not hasattr(tweens, "tween_fn"):
            self._apply_placement_now(window, end_x, end_y)
            return

        tag = f"window_tiling:{id(window)}"
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(tag)
        window._window_tiling_animating = True
        # Position-only motion: any superseded size tween is gone, so return to
        # the native zoom draw.
        self._clear_zoom_animation_state(window)
        self._note_animation_started(window, duration)

        last = [start_x, start_y]

        def _apply(t: float) -> None:
            next_x = round(start_x + ((end_x - start_x) * float(t)))
            next_y = round(start_y + ((end_y - start_y) * float(t)))
            dx = int(next_x - last[0])
            dy = int(next_y - last[1])
            if dx != 0 or dy != 0:
                window.move_by(dx, dy)
                last[0], last[1] = next_x, next_y

        def _finish() -> None:
            window._window_tiling_animating = False
            self._clear_animation_deadline(window)

        try:
            handle = tweens.tween_fn(
                float(duration), _apply, easing="ease_in_out", on_complete=_finish, tag=tag
            )
        except Exception:
            handle = None

        queued = handle is not None
        if queued and hasattr(handle, "is_complete"):
            try:
                queued = not bool(handle.is_complete)
            except Exception:
                queued = True
        if not queued:
            # The scheduler did not queue the motion: land on the target now.
            self._apply_placement_now(window, end_x, end_y)

    def _animate_window_zoom_only(
        self, window: WindowControl, target_zoom: float, *, duration: float = 0.12
    ) -> None:
        """Ease the render zoom and leave the position alone.

        The drag preview needs this: the dragged window follows the pointer, so a position tween
        toward a stale rect fights the drag. Every motion moved the window and the tween pulled it
        back to where the fit was computed, which accumulated into the window walking off screen.
        """
        start_zoom = float(getattr(window, "zoom", 1.0) or 1.0)
        target = float(target_zoom)
        if abs(start_zoom - target) < 1e-6:
            return
        tweens = getattr(self.app, "tweens", None)
        if duration <= 0.0 or tweens is None or not hasattr(tweens, "tween_fn"):
            self._set_window_zoom(window, target)
            return
        tag = f"window_zoom_preview:{id(window)}"
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(tag)

        def _apply(t: float) -> None:
            self._set_window_zoom(window, start_zoom + (target - start_zoom) * float(t))

        def _finish(_handle: object = None) -> None:
            self._set_window_zoom(window, target)

        try:
            tweens.tween_fn(
                float(duration), _apply, easing="ease_in_out", on_complete=_finish, tag=tag
            )
        except Exception:
            self._set_window_zoom(window, target)

    def _animate_window_scale_and_move(
        self,
        window: WindowControl,
        target_x: int,
        target_y: int,
        target_zoom: float,
        *,
        duration: float,
        warm_at: float = 0.75,
    ) -> None:
        """Grow/shrink to *target_zoom* while gliding to the target position.

        Two tweens run in parallel with the same easing and duration: one for
        the render zoom, one for the rect position. Because both interpolate on
        the same curve, the window's *displayed* center moves linearly from its
        start center to the target center while its box scales -- the grow/
        shrink-from-center feel, with the position math left to the mover.

        Both tweens share the tiling tag, so cancelling layout motion (a drag
        grabbing the window) stops the size animation with it.
        """
        tweens = getattr(self.app, "tweens", None)
        tag = f"window_tiling:{id(window)}"
        if duration <= 0.0 or tweens is None or not hasattr(tweens, "tween_fn"):
            self._set_window_zoom(window, float(target_zoom))
            self._apply_placement_now(window, target_x, target_y)
            return

        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(tag)
            # The drag-preview zoom tween must not survive the commit: left running it
            # keeps driving the window toward the preview scale and fights the committed
            # placement (an immediate commit landed the window at the preview zoom
            # instead of the committed one).
            cancel_for_tag(f"window_zoom_preview:{id(window)}")

        start_rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        start_zoom = float(getattr(window, "zoom", 1.0) or 1.0)
        if not bool(getattr(window, "_window_zoom_animating", False)):
            # Freeze the render reference at the tween's start scale so the
            # window can keep drawing with visuals cached at rest.
            window._window_zoom_animation_reference = start_zoom
            window._zoom_canvas_token = None
        window._window_zoom_animation_target = float(target_zoom)
        window._window_zoom_warm_at = float(warm_at)
        move_by = getattr(window, "move_by", None)
        last = [int(start_rect.x), int(start_rect.y)]
        last_zoom = [start_zoom]
        finished = [False]
        window._window_tiling_animating = True
        # Tell the window to draw from a natural-size buffer while the scale is
        # changing; per-frame re-rasterisation of its controls is the hot spot.
        window._window_zoom_animating = True
        self._note_animation_started(window, duration)

        def _shift(dx: int, dy: int) -> None:
            if (dx != 0 or dy != 0) and callable(move_by):
                move_by(dx, dy)

        # The window draws at its rect's origin scaled by the zoom, so the *visible* box's centre
        # sits half a scaling-inset away from the rect's centre. Interpolating the rect alone made
        # the visible box travel a parallel path (up to half a window away) and only meet its slot
        # at the end. Interpolate the visible centre instead and derive the rect from it.
        natural_size = self._natural_size(window)
        natural_w = max(1, int(natural_size[0] if natural_size else start_rect.width))
        natural_h = max(1, int(natural_size[1] if natural_size else start_rect.height))
        centre_start_x = start_rect.x + natural_w * start_zoom / 2.0
        natural_centre_y = start_rect.y + natural_h * start_zoom / 2.0
        centre_end_x = int(target_x) + natural_w * float(target_zoom) / 2.0
        centre_end_y = int(target_y) + natural_h * float(target_zoom) / 2.0

        def _apply_position(t: float) -> None:
            zoom_now = start_zoom + ((float(target_zoom) - start_zoom) * float(t))
            centre_x = centre_start_x + ((centre_end_x - centre_start_x) * float(t))
            centre_y = natural_centre_y + ((centre_end_y - natural_centre_y) * float(t))
            next_x = round(centre_x - (natural_w * zoom_now) / 2.0)
            next_y = round(centre_y - (natural_h * zoom_now) / 2.0)
            dx = int(next_x - last[0])
            dy = int(next_y - last[1])
            if dx != 0 or dy != 0:
                _shift(dx, dy)
                last[0], last[1] = next_x, next_y

        def _apply_zoom(t: float) -> None:
            zoom = start_zoom + ((float(target_zoom) - start_zoom) * float(t))
            if abs(zoom - last_zoom[0]) > 1e-6:
                self._set_window_zoom(window, zoom)
                last_zoom[0] = zoom

        def _finish() -> None:
            if finished[0]:
                return
            finished[0] = True
            self._set_window_zoom(window, float(target_zoom))
            rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
            _shift(int(target_x) - int(rect.x), int(target_y) - int(rect.y))
            window._window_tiling_animating = False
            self._clear_zoom_animation_state(window)
            self._clear_animation_deadline(window)

        queued_any = False
        for apply_fn in (_apply_position, _apply_zoom):
            try:
                handle = tweens.tween_fn(
                    float(duration),
                    apply_fn,
                    easing="ease_in_out",
                    on_complete=_finish,
                    tag=tag,
                )
            except Exception:
                handle = None
            queued = handle is not None
            if queued and hasattr(handle, "is_complete"):
                try:
                    queued = not bool(handle.is_complete)
                except Exception:
                    queued = True
            queued_any = queued_any or queued
        if not queued_any:
            self._set_window_zoom(window, float(target_zoom))
            self._apply_placement_now(window, target_x, target_y)

    def _apply_placement_now(self, window: WindowControl, target_x: int, target_y: int) -> None:
        """Move a window onto ``(target_x, target_y)`` without animating.

        Any in-flight tiling tween for the window is cancelled first: a pending
        tween would otherwise keep driving the window along its old path after
        the snap (e.g. an immediate re-tile during an animation).
        """
        self._cancel_window_motion(window)
        current = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        window._window_tiling_animating = False
        dx = int(target_x) - int(current.x)
        dy = int(target_y) - int(current.y)
        if dx != 0 or dy != 0:
            window.move_by(dx, dy)

    @staticmethod
    def _clear_zoom_animation_state(window: WindowControl) -> None:
        """Return a window to the crisp native zoom draw."""
        window._window_zoom_animating = False
        window._window_zoom_animation_reference = None
        window._window_zoom_animation_target = None
        window._window_zoom_warm_at = None
        window._zoom_canvas_token = None

    def _note_animation_started(self, window: WindowControl, duration: float) -> None:
        """Remember when this window's current layout tween will finish."""
        if duration > 0.0:
            window._window_tiling_animation_deadline = float(self._clock()) + float(duration)
        else:
            window._window_tiling_animation_deadline = None

    def _remaining_animation_seconds(self, window: WindowControl) -> float | None:
        """Remaining time of the in-flight tween, or None when none is running.

        A relayout retargets an animating window instead of restarting the full
        duration: the new tween reuses the time left on the original one, so
        repeated solves cannot stretch the animation or snap it to the end.
        """
        if not (
            bool(getattr(window, "_window_tiling_animating", False))
            or bool(getattr(window, "_window_zoom_animating", False))
        ):
            return None
        deadline = getattr(window, "_window_tiling_animation_deadline", None)
        if not isinstance(deadline, (int, float)):
            return None
        remaining = float(deadline) - float(self._clock())
        if remaining <= 1e-4:
            return None
        return remaining

    @staticmethod
    def _clear_animation_deadline(window: WindowControl) -> None:
        window._window_tiling_animation_deadline = None

    def _cancel_window_motion(self, window: WindowControl) -> None:
        tweens = getattr(self.app, "tweens", None)
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(f"window_tiling:{id(window)}")
            cancel_for_tag(f"window_zoom_preview:{id(window)}")
        # A cancelled size tween leaves the live scale where it stopped; draw it
        # natively again rather than through the animation buffer.
        self._clear_zoom_animation_state(window)
        self._clear_animation_deadline(window)

    @staticmethod
    def _set_window_tiling_target(window: WindowControl, target_x: int, target_y: int) -> None:
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        window._window_tiling_target_rect = Rect(int(target_x), int(target_y), int(rect.width), int(rect.height))

    @staticmethod
    def _full_window_rect(window: WindowControl) -> Rect:
        """On-screen geometry: render zoom applied, natural rect untouched."""
        display = getattr(window, "display_rect", None)
        if isinstance(display, Rect):
            return Rect(display)
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        zoom = float(getattr(window, "zoom", 1.0) or 1.0)
        if abs(zoom - 1.0) > 1e-6:
            return Rect(
                int(rect.x),
                int(rect.y),
                max(1, round(int(rect.width) * zoom)),
                max(1, round(int(rect.height) * zoom)),
            )
        return Rect(rect.x, rect.y, rect.width, rect.height)

    def _natural_size(self, window: WindowControl) -> tuple[int, int]:
        """The window's unscaled size: packing never sees the zoomed rect.

        Windows keep their natural rect and carry the scale in ``zoom``, so the
        rect (not ``display_rect``) is the natural size. Cache it on the window
        so a solve never re-measures the subtree.
        """
        natural = getattr(window, "_window_layout_natural_size", None)
        if natural is None:
            rect = Rect(getattr(window, "rect", Rect(0, 0, 1, 1)))
            natural = (max(1, int(rect.width)), max(1, int(rect.height)))
            window._window_layout_natural_size = natural
        return int(natural[0]), int(natural[1])

    def _natural_rect(self, window: WindowControl) -> Rect:
        """Live position with the window's natural (unzoomed) size."""
        rect = self._full_window_rect(window)
        width, height = self._natural_size(window)
        return Rect(int(rect.x), int(rect.y), width, height)

    @staticmethod
    def _set_window_zoom(window: WindowControl, zoom: float) -> None:
        """Set the render zoom; the window keeps its natural size and contents."""
        current = float(getattr(window, "zoom", 1.0) or 1.0)
        if abs(current - float(zoom)) < 1e-6:
            return
        window.zoom = float(zoom)
        invalidate = getattr(window, "invalidate", None)
        if callable(invalidate):
            invalidate()

    def _resize_dragged_at_grab(self, window: WindowControl, target_zoom: float) -> None:
        """Scale the dragged window about the point the user is holding.

        ``display_rect`` is anchored at the window's top-left, so a plain zoom change moves the
        grabbed titlebar point (and, with it, everything the user is aiming with). Holding the grab
        fraction still under the pointer keeps the title where the hand is while the box takes the
        size the solution will give it.
        """
        current = float(getattr(window, "zoom", 1.0) or 1.0)
        if abs(current - float(target_zoom)) < 1e-4:
            return
        fraction = getattr(window, "_drag_grab_fraction", None)
        pointer = getattr(window, "_drag_grab_pointer", None)
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        self._set_window_zoom(window, float(target_zoom))
        if not (fraction and pointer) or rect.width <= 0 or rect.height <= 0:
            return
        move_by = getattr(window, "move_by", None)
        if not callable(move_by):
            return
        target_left = float(pointer[0]) - float(fraction[0]) * rect.width * float(target_zoom)
        target_top = float(pointer[1]) - float(fraction[1]) * rect.height * float(target_zoom)
        # Keep the re-anchor inside the drag bounds: the panel clamps the window to the
        # bounded area, so an unclamped re-anchor at an edge fought the clamp every frame
        # -- the window bounced off the edge and the grabbed point slid off the titlebar.
        # The same rect the panel's limits read, sized at the target zoom so both writers
        # settle on the same edge.
        bounds = getattr(self.app, "bounded_area_rect", None)
        if callable(bounds):
            area = Rect(bounds())
            drawn_w = max(1, round(rect.width * float(target_zoom)))
            drawn_h = max(1, round(rect.height * float(target_zoom)))
            target_left = min(
                max(target_left, float(area.left)),
                float(max(area.left, area.right - drawn_w)),
            )
            target_top = min(
                max(target_top, float(area.top)),
                float(max(area.top, area.bottom - drawn_h)),
            )
        move_by(round(target_left - rect.left), round(target_top - rect.top))

    def _animate_dragged_zoom_at_grab(
        self, window: WindowControl, target_zoom: float, *, duration: float = 0.14
    ) -> None:
        """Ease the dragged window to a new preview scale, keeping the grab under the pointer.

        ``_resize_dragged_at_grab`` is an instant set, so calling it once per preview change made
        the window jump between sizes. The tween drives that same resize every frame, which gives
        a smooth scale *and* keeps the grabbed point fixed while it interpolates.
        """
        start = float(getattr(window, "zoom", 1.0) or 1.0)
        target = float(target_zoom)
        if abs(start - target) < 1e-4:
            return
        tweens = getattr(self.app, "tweens", None)
        tag = f"window_zoom_preview:{id(window)}"
        if duration <= 0.0 or tweens is None or not hasattr(tweens, "tween_fn"):
            self._resize_dragged_at_grab(window, target)
            return
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(tag)

        def _apply(t: float) -> None:
            self._resize_dragged_at_grab(window, start + (target - start) * float(t))

        def _finish(_handle: object = None) -> None:
            self._resize_dragged_at_grab(window, target)

        try:
            tweens.tween_fn(
                float(duration), _apply, easing="ease_in_out", on_complete=_finish, tag=tag
            )
        except Exception:
            self._resize_dragged_at_grab(window, target)

    def _layout_rects(self, windows: list[WindowControl]) -> dict[WindowControl, Rect]:
        """Committed layout rect per window: what the user currently sees."""
        return {window: self._layout_reference_rect(window) for window in windows}

    @staticmethod
    def _is_mid_animation(window: WindowControl) -> bool:
        """True while a layout tween *or* a visibility transition is running.

        Both mechanisms leave the live rect in flight while the committed target
        stays stable, and they are independent: a fade does not set the tiling
        flag, and a tile tween does not start a transition.
        """
        if bool(getattr(window, "_window_tiling_animating", False)):
            return True
        checker = getattr(window, "is_visibility_transition_active", None)
        if callable(checker):
            return bool(checker())
        return False

    @staticmethod
    def _layout_reference_rect(window: WindowControl) -> Rect:
        """Return the window's committed position for reasoning about layout.

        While a window is mid-animation its live rect is in flight, so the
        committed target is used instead; once settled the live rect *is* the
        committed position. A window that was dragged away from its old target
        therefore reports where it actually is.
        """
        current = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        target = getattr(window, "_window_tiling_target_rect", None)
        if isinstance(target, Rect) and WindowLayoutHandler._is_mid_animation(window):
            return Rect(target)
        return current

    # ------------------------------------------------------------------
    # Centering helpers
    # ------------------------------------------------------------------
    def _center_window(self, window: WindowControl, work_area: Rect | None = None) -> None:
        bounds = Rect(self.app.surface.get_rect()) if work_area is None else Rect(work_area)
        rect = self._full_window_rect(window)
        target = Rect(0, 0, rect.width, rect.height)
        target.center = bounds.center
        self._set_window_tiling_target(window, int(target.x), int(target.y))
        current = Rect(window.rect)
        window.move_by(target.x - current.x, target.y - current.y)

    def center_windows(self, windows: Iterable[WindowControl]) -> None:
        for window in windows:
            if window is None:
                continue
            self._center_window(window)

    # ------------------------------------------------------------------
    # Spatial row grouping (used to derive solve order from current layout)
    # ------------------------------------------------------------------
    def _reorder_container(self, container: list, desired: list[WindowControl]) -> None:
        """Reorder, in place, the slots of ``container`` occupied by ``desired``.

        Only positions that currently hold windows from ``desired`` are
        rewritten; all other nodes keep their slots. ``desired`` is ordered
        back-to-front (lower index = drawn earlier = further back).
        """
        member = set(desired)
        ordered = [window for window in desired if window in container]
        slots = [index for index, node in enumerate(container) if node in member]
        for slot, window in zip(slots, ordered):
            container[slot] = window

    def _layout_containers(self, members: set[WindowControl]) -> list[list]:
        """Distinct scene-graph lists that hold at least one layout member."""
        containers: list[list] = []
        seen_ids: set[int] = set()
        for window in members:
            parent = getattr(window, "parent", None)
            container = getattr(parent, "children", None)
            if not isinstance(container, list) or window not in container:
                container = getattr(self._bound_scene(), "nodes", None)
            if isinstance(container, list) and id(container) not in seen_ids:
                containers.append(container)
                seen_ids.add(id(container))
        return containers

    # ------------------------------------------------------------------
    # Applying placements
    # ------------------------------------------------------------------
    def _apply_placements(
        self,
        placements: dict[WindowControl, tuple[int, int]],
        snapshot: _SceneSnapshot | None,
        *,
        immediate: bool,
        immediate_windows: Iterable[WindowControl] | None = None,
        skip_windows: set[WindowControl] | None = None,
        clamp: bool = False,
        zoom: float | None = None,
        zooms: dict[WindowControl, float] | None = None,
        duration: float | None = None,
    ) -> None:
        """Commit and move every window to its solved target, animating scale.

        Layout targets are applied verbatim (``clamp=False``): a single row grid
        may legitimately extend beyond the work area, and clamping an overflowing
        row would push it on top of the rows above. Only drag-end positions are
        clamped (`_clamp_window_drag_target` on the parent).

        ``zooms`` carries a per-window render scale (the focused solve); it takes
        precedence over the uniform ``zoom``. The size tween runs in parallel
        with the position tween so a window grows/shrinks about its moving
        center instead of resizing after it lands.
        """
        if immediate:
            duration = 0.0
        elif duration is None:
            duration = WINDOW_TILING_ANIMATION_DURATION_SECONDS
        immediate_set = set(immediate_windows or ())
        skip = skip_windows or set()
        target_zooms: dict[WindowControl, float] = {}
        scale_windows: list[WindowControl] = []
        for window in placements:
            if window in skip:
                continue
            target_zoom = (
                zooms.get(window)
                if zooms is not None
                else (float(zoom) if zoom is not None else None)
            )
            if target_zoom is not None:
                # No committed layout may draw a window below the tiler's floor. Edge drops are
                # allowed to reach the lower drop floor, so that is the bound used here: a fit that
                # wants to go lower is a bad fit (it squeezed a window into a sliver).
                target_zoom = max(
                    min(float(self.min_zoom), float(self.drop_min_zoom)),
                    float(target_zoom),
                )
            if target_zoom is None:
                continue
            target_zooms[window] = float(target_zoom)
            if abs(float(getattr(window, "zoom", 1.0) or 1.0) - float(target_zoom)) > 1e-6:
                scale_windows.append(window)
        # Stagger the target-scale prewarm: each window flips its render
        # reference from the start scale to the target scale at a different
        # point in the tween, so no single frame rebuilds every control.
        scale_count = len(scale_windows)
        warm_slots = {
            window: (
                0.55 + (0.4 * index / (scale_count - 1)) if scale_count > 1 else 0.8
            )
            for index, window in enumerate(scale_windows)
        }
        stagger_slots: dict[WindowControl, int] = {}
        stagger_index = 0
        for window in placements:
            if window in skip or window in immediate_set:
                continue
            stagger_slots[window] = stagger_index
            stagger_index += 1
        for window, (target_x, target_y) in placements.items():
            if window in skip:
                continue
            if clamp:
                clamped_x, clamped_y = self._clamp_target(
                    window, int(target_x), int(target_y), snapshot
                )
            else:
                clamped_x, clamped_y = (int(target_x), int(target_y))
            target_zoom = target_zooms.get(window)
            self._set_window_tiling_target(window, clamped_x, clamped_y)
            current = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
            if duration <= 0.0 or window in immediate_set:
                if target_zoom is not None:
                    self._set_window_zoom(window, float(target_zoom))
                self._apply_placement_now(window, clamped_x, clamped_y)
                continue
            zoom_changes = target_zoom is not None and abs(
                float(getattr(window, "zoom", 1.0) or 1.0) - float(target_zoom)
            ) > 1e-6
            window_duration = duration
            if duration > 0.0:
                remaining = self._remaining_animation_seconds(window)
                if remaining is not None:
                    window_duration = remaining
                else:
                    step = max(0.0, float(self.animation_stagger_seconds))
                    limit = max(0.0, float(self.animation_stagger_max_seconds))
                    stagger = min(limit, stagger_slots.get(window, 0) * step)
                    window_duration = duration + stagger
            if zoom_changes and target_zoom is not None:
                self._animate_window_scale_and_move(
                    window,
                    clamped_x,
                    clamped_y,
                    float(target_zoom),
                    duration=window_duration,
                    warm_at=warm_slots.get(window, 0.8),
                )
            elif (clamped_x, clamped_y) != (int(current.x), int(current.y)):
                self._animate_window_to(
                    window, clamped_x, clamped_y, duration=window_duration
                )
            elif bool(getattr(window, "_window_tiling_animating", False)):
                # The new solution is already satisfied in place: stop the old
                # tween instead of letting it continue toward a stale target.
                self._cancel_window_motion(window)

    def arrange_windows(
        self,
        newly_visible: Iterable[WindowControl] | None = None,
        raised_windows: Iterable[WindowControl] | None = None,
        demoted_windows: Iterable[WindowControl] | None = None,
        *,
        include_hidden: bool = False,
        immediate: bool = False,
        immediate_windows: Iterable[WindowControl] | None = None,
        force: bool = False,
        preserve_existing_rows: bool = False,
        as_visibility_event: bool = False,
        focused_window: WindowControl | None = None,
    ) -> None:
        """Lay the scene's windows out as rows. This is the only layout path."""
        # Raise/lower are z-order requests, independent of the rows: apply them to the scene order
        # before the snapshot, so the layout reads the order the user asked for.
        nodes = getattr(self._bound_scene(), "nodes", None)
        if nodes is not None:
            for window in demoted_windows or ():
                if window in nodes:
                    nodes.remove(window)
                    nodes.insert(0, window)
            for window in raised_windows or ():
                if window in nodes:
                    nodes.remove(window)
                    nodes.append(window)
        snapshot = self._scene_snapshot()
        windows = self._ordered_windows(bool(include_hidden), snapshot)
        if not self.enabled and not force:
            return
        if not windows:
            # Row-management invariant: the layout always holds at least one row, and with an
            # empty window set that row is empty. Without this normalization the structure went
            # stale on the last close (it kept holding the departed windows) instead of settling
            # on the minimum.
            self._row_rows = [[]]
            return
        work = self._work_area_rect(snapshot)
        if work.width <= 0 or work.height <= 0:
            return
        if focused_window is not None and focused_window in set(windows):
            self.focused_window = focused_window
        self.commit_row_layout(
            list(windows),
            work,
            snapshot,
            immediate=bool(immediate),
            immediate_windows=immediate_windows,
        )
        if windows:
            self._recently_shown = {windows[0]}

    def arrange_windows_for_drop(
        self,
        window: WindowControl,
        drop_point: tuple[int, int] | None = None,
        *,
        include_hidden: bool = False,
        immediate: bool = False,
        force: bool = False,
        demoted_windows: Iterable[WindowControl] | None = None,
        promoted_windows: Iterable[WindowControl] | None = None,
        pin_first_row: bool = False,
    ) -> None:
        """Commit a drop using the row rules (a border edge opens/splices, a band joins).

        The logical mouse position aims the drop (intent LAY-033); the dragged window's border
        contact against the work area classifies the edge gesture. Without a pointer -- a
        degenerate call -- the window's own centre stands in.
        """
        if window is None or (not self.enabled and not force):
            return
        if drop_point is None:
            rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
            drop_point = (int(rect.centerx), int(rect.centery))
        self.row_drop(window, drop_point, immediate=bool(immediate))

    def _drop_rects(self, windows: list[WindowControl], dragged: WindowControl) -> dict[WindowControl, Rect]:
        """Reference rects for drop resolution.

        The dragged window reports where the user dropped it; every other window
        reports its committed position from before the drag started, so preview
        animations cannot move the resolved slot.
        """
        rects: dict[WindowControl, Rect] = {}
        for window in windows:
            if window is dragged:
                rects[window] = self._natural_rect(window)
                continue
            committed = None
            if self._drag_session_rects is not None:
                committed = self._drag_session_rects.get(window)
            if isinstance(committed, Rect):
                rects[window] = Rect(committed)
            else:
                rects[window] = self._layout_reference_rect(window)
        return rects

    def row_state_for(self, windows: list[WindowControl]) -> list[list[WindowControl]]:
        """Repair the row structure to exactly *windows*, keeping row order and membership.

        A window that is not already in a row joins the last row; a structure with no rows yet is
        seeded with one row holding every window, which is the natural reading of a fresh scene.
        """
        live = set(windows)
        rows = [
            [member for member in row if member in live]
            for row in (self._row_rows or [])
            if row
        ]
        rows = [row for row in rows if row]
        if not rows:
            # Minimum one row: with windows the fresh seed holds them all; with an empty
            # window set the single row is empty (the desktop always has a row to drop into).
            rows = [list(windows)] if windows else [[]]
        else:
            known = {member for row in rows for member in row}
            for window in windows:
                if window not in known:
                    rows[-1].append(window)
        self._row_rows = rows
        return rows

    def _committed_row_geometry(
        self, windows: list[WindowControl], dragged: WindowControl | None = None
    ) -> list[_DragRow]:
        """Per-row committed geometry in row order: band top/height and the shared scale.

        The source of truth is the committed layout, not the live scene: during a drag session
        the rects and zooms captured at session start (``_drag_session_rects`` /
        ``_drag_session_zooms``), otherwise each window's committed reference rect and live
        zoom. Rows are repaired against *windows* first, so a hidden or departed member holds
        no band. The band of a row is the vertical extent of its members' drawn boxes; the
        scale is the lowest member zoom, because a row shares one scale and tween residue may
        leave members a hair apart.

        *dragged* is the window in flight. The drop aims by the logical mouse position, never by
        the in-flight window's position, so without a session rect the window contributes its zoom
        to the row scale but not its position to the band extent; a row whose only member is the
        dragged window then holds no band at all (the row empties when the window leaves). Drop
        classification uses this reading; the plan geometry keeps every member (its anchor is
        clamped to the work area instead).
        """
        rows = self.row_state_for(list(windows))
        session_rects = self._drag_session_rects
        session_zooms = self._drag_session_zooms
        geometry: list[_DragRow] = []
        for row in rows:
            tops: list[int] = []
            bottoms: list[int] = []
            scales: list[float] = []
            for member in row:
                zoom = float(getattr(member, "zoom", 1.0) or 1.0)
                committed = session_rects.get(member) if session_rects is not None else None
                if isinstance(committed, Rect):
                    top = int(committed.y)
                    if session_zooms is not None:
                        zoom = float(session_zooms.get(member, 1.0))
                elif member is dragged:
                    # In flight without a session rect: the drop aims by the pointer, not by this
                    # position, so it is not a committed band position. The zoom still counts.
                    scales.append(zoom)
                    continue
                else:
                    rect = self._layout_reference_rect(member)
                    top = int(rect.y)
                natural_height = self._natural_size(member)[1]
                tops.append(top)
                bottoms.append(top + round(natural_height * zoom))
                scales.append(zoom)
            if not tops:
                # Every member is the dragged window in flight: the row empties when the window
                # leaves, so it holds no band to classify against.
                continue
            geometry.append(
                _DragRow(
                    members=list(row),
                    band_top=min(tops),
                    band_height=max(bottoms) - min(tops),
                    scale=min(scales),
                )
            )
        return geometry

    @staticmethod
    def _row_band_height(
        members: list[WindowControl], scale: float, sizes: dict[WindowControl, tuple[int, int]]
    ) -> int:
        """A row's band height: its tallest member drawn at *scale* (the engine's rule)."""
        tallest = max(
            max(1, int(sizes.get(member, (1, 1))[1])) * scale for member in members
        )
        return max(1, round(tallest))

    def _plan_geometry(
        self,
        windows: list[WindowControl],
        rows: list[list[WindowControl]],
        work: Rect,
        sizes: dict[WindowControl, tuple[int, int]],
        *,
        dragged: WindowControl,
        recency: dict[WindowControl, int] | None,
    ) -> tuple[dict[WindowControl, Rect], dict[WindowControl, float], list[list[WindowControl]], list[WindowControl]]:
        """Geometry for a drop plan: the row-local reaction.

        A drop plan derives its geometry from the committed layout; the canonical solve
        (``commit_row_layout``/``row_layout``/``arrange_windows``) keeps the engine.
        """
        committed = self._committed_row_geometry(list(windows))
        return self._local_row_geometry(
            rows, committed, work, sizes, dragged=dragged, recency=recency
        )

    def _local_row_geometry(
        self,
        rows: list[list[WindowControl]],
        committed: list[_DragRow],
        work: Rect,
        sizes: dict[WindowControl, tuple[int, int]],
        *,
        dragged: WindowControl,
        recency: dict[WindowControl, int] | None = None,
    ) -> tuple[dict[WindowControl, Rect], dict[WindowControl, float], list[list[WindowControl]], list[WindowControl]]:
        """Row-local geometry for a drag preview.

        Only the rows whose membership the gesture changes are re-solved: the destination row
        grows to ``row_scale(members + dragged)`` and evicts per the engine rule when it falls
        below ``min_zoom`` (the drain previews live), the source row keeps its committed
        scale with its band shrunk to the tallest remaining member, and a new row is capped to
        the vertical space the other rows leave, floored at ``min_zoom``. A new row -- boundary
        (opened at the work area's top or bottom) or interior (a gap insert) -- never joins
        away: when the stack overflows, the whole arrangement compresses by one uniform factor
        (the canonical solve's vertical shrink) so the row the gesture asked for always opens
        and the restack fits by construction. Every other row keeps its committed band and
        positions byte-for-byte. Vertical reaction is position-only: rows below a changed band
        shift by the band delta; their scale never changes -- except under compression: new-row
        compression rescales every row by the single factor, and a join whose vertical cap
        would squeeze the destination below the commit floor compresses the non-destination
        rows by that same single factor so the floored band still fits the work area.
        """
        gap = max(0, self._chrome(self.gap))
        min_zoom = float(self.min_zoom)
        evicted: list[WindowControl] = []

        # Match each final row to the committed band it came from. Classification preserves row
        # order and only ever inserts the dragged window, so membership identifies the band; a
        # row with no committed match is a new row holding the dragged window alone.
        pending: list[tuple[_DragRow, list[WindowControl]]] = [
            (band, [member for member in band.members if member is not dragged])
            for band in committed
        ]
        entries: list[_LocalRowEntry] = []
        for row in rows:
            members = list(row)
            non_dragged = [member for member in members if member is not dragged]
            match = None
            if non_dragged:
                for index, (_band, remaining) in enumerate(pending):
                    if remaining == non_dragged:
                        match = index
                        break
            if match is None:
                entries.append(_LocalRowEntry(band=None, members=members))
            else:
                matched_band, _remaining = pending.pop(match)
                entries.append(_LocalRowEntry(band=matched_band, members=members))

        # Per-entry scale and band height.
        for entry in entries:
            band = entry.band
            members = entry.members
            if band is None:
                # A new row's width scale is provisional; the vertical cap comes below.
                entry.scale = row_scale(members, sizes, int(work.width), gap)
                continue
            if set(members) == set(band.members):
                # Within-row reorder: scale and band are invariant.
                entry.scale = band.scale
                entry.height = band.band_height
                continue
            if set(members) < set(band.members):
                # Source row: a member left. It keeps its committed scale; the band
                # shrinks to the tallest remaining member and rows below shift up.
                entry.scale = band.scale
                entry.height = self._row_band_height(members, band.scale, sizes)
                continue
            # Destination row: membership grew -- re-scale to fit, evicting per the engine
            # rule when the row falls below the floor (the drain previews live).
            scale = row_scale(members, sizes, int(work.width), gap)
            while scale < min_zoom and len(members) > 1:
                victim = _oldest(members, recency)
                members.remove(victim)
                evicted.append(victim)
                scale = row_scale(members, sizes, int(work.width), gap)
            entry.scale = scale
            entry.height = self._row_band_height(members, scale, sizes)

        # New-row fit: the row may only take the vertical space the other rows leave,
        # floored at min_zoom. A new row -- boundary (opened at the work area's top or
        # bottom) or interior (a gap insert) -- never joins away: when the stack
        # overflows, the whole arrangement compresses by one uniform factor (the
        # canonical solve's vertical shrink), so the row the gesture asked for always
        # opens and the restack fits by construction. This is also what keeps the drop
        # hint truthful: the classification opened a row at the aimed seam, so the plan
        # must place one there instead of folding the window into a peer row.
        gap_total = gap * max(0, len(entries) - 1)
        for entry in entries:
            if entry.band is not None or entry.height is not None:
                continue
            dragged_height = max(1, int(sizes.get(dragged, (1, 1))[1]))
            others = sum(int(other.height or 0) for other in entries if other is not entry)
            available = int(work.height) - others - gap_total
            scale = (
                min(float(entry.scale), available / dragged_height)
                if available > 0
                else 0.0
            )
            if scale >= min_zoom:
                entry.scale = scale
                entry.height = max(1, round(dragged_height * scale))
                continue
            # Whole-arrangement compression: one uniform factor over every existing
            # row's height, mirroring the canonical solve's vertical shrink. The new
            # row then takes exactly the vertical space the compressed rows leave, so
            # the restack fits by construction. Rounding each row's height
            # independently can drift the total a few pixels over the budget; the
            # remainder absorbs that drift. The requested row opens instead of the
            # gesture merging into a peer row.
            base_scale = float(entry.scale)
            new_height = max(1, round(dragged_height * base_scale))
            heights_sum = others + new_height
            factor = (
                float(int(work.height) - gap_total) / float(heights_sum)
                if heights_sum > 0
                else 0.0
            )
            factor = max(0.0, min(1.0, factor))
            for other in entries:
                if other is entry:
                    continue
                other.scale = float(other.scale) * factor
                other.height = max(1, round(int(other.height or 0) * factor))
            # Named 'space_remaining', not 'remaining': the band loop above binds
            # 'remaining' to a member list, and mypy types the whole function scope.
            space_remaining = (
                int(work.height)
                - gap_total
                - sum(
                    int(other.height or 0)
                    for other in entries
                    if other is not entry
                )
            )
            entry.scale = (
                min(base_scale, float(space_remaining) / float(dragged_height))
                if dragged_height > 0 and space_remaining > 0
                else 0.0
            )
            entry.height = max(1, round(dragged_height * entry.scale))

        # The stack starts at the committed top, floored at the work area (a polluted band
        # top must not pull a new row above it).
        anchor = (
            max(int(committed[0].band_top), int(work.top))
            if committed
            else int(work.top)
        )

        # Vertical budget for a grown row: a row whose membership
        # grew may only take the vertical space the other rows leave. The width fit alone
        # ignores the stack height -- on a canonically shrunk stack a join re-scales the row
        # to its width fit, un-shrinking it toward full size, and the restack then pushes the
        # rows below past the work area's bottom (reported: windows grow until full size and
        # run off the bottom). Cap the band to the remaining space: untouched rows keep their
        # committed bands byte-for-byte, the source keeps its committed scale,
        # and the stack fits by construction. There is no eviction floor here: vertical fit
        # is absolute, mirroring the canonical solve's uniform shrink, which carries no floor.
        for entry in entries:
            cap_band = entry.band
            if cap_band is None:
                continue
            # Membership alone does not mark an untouched row: a row re-solved upward
            # toward its width fit must be capped even when its membership matches the
            # committed band -- un-shrinking it would push the rows below past the work
            # area's bottom (the reported overflow). A row keeps its committed band only
            # when it neither grew nor re-scaled upward.
            if set(entry.members) <= set(cap_band.members) and float(entry.scale) <= float(
                cap_band.scale
            ):
                continue
            others = sum(int(other.height or 0) for other in entries if other is not entry)
            available = int(work.bottom) - anchor - gap * max(0, len(entries) - 1) - others
            tallest = self._row_band_height(entry.members, 1.0, sizes)
            cap_scale = (
                float(available) / float(tallest)
                if available > 0 and tallest > 0
                else 0.0
            )
            # The commit floors every zoom at min(min_zoom, drop_min_zoom) so a fit
            # never squeezes a window into a sliver. When the cap would squeeze the
            # destination below that floor, the committed window draws taller than
            # this band and overshoots the indicator onto the row below (reported:
            # the landed window covers the next row). Floor the band at the same
            # floor so the plan and the commit agree on the drawn height -- and
            # compress the non-destination rows by one uniform factor (the canonical
            # solve's vertical shrink, mirroring the new-row compression above) so the
            # floored band still fits the work area; without it the restack pushes the
            # rows below past the work area's bottom on an over-packed stack.
            commit_floor = min(float(self.min_zoom), float(self.drop_min_zoom))
            floored = cap_scale < commit_floor
            if floored:
                cap_scale = commit_floor
            if cap_scale < float(entry.scale):
                entry.scale = cap_scale
                entry.height = self._row_band_height(entry.members, cap_scale, sizes)
                if floored:
                    shortfall = int(entry.height or 0) - available
                    if shortfall > 0 and others > shortfall:
                        factor = float(others - shortfall) / float(others)
                        for other in entries:
                            if other is entry:
                                continue
                            other.scale = float(other.scale) * factor
                            # Recompute from the new scale (the destination's own height uses
                            # the same rule) rather than scaling the already-rounded band
                            # height: the extra rounding step can drift the restack a pixel
                            # past the work area's bottom on an over-packed stack.
                            other.height = self._row_band_height(
                                other.members, other.scale, sizes
                            )

        # Vertical restack: contiguous from the anchor. Rows above every change keep their
        # committed top; rows below a changed band shift by the band delta -- position only,
        # their scale never changes.
        cursor = anchor
        for entry in entries:
            entry.top = cursor
            cursor += int(entry.height or 0) + gap

        # Horizontal strips mirror the engine: a centred strip, members centred in the band.
        rects: dict[WindowControl, Rect] = {}
        zooms: dict[WindowControl, float] = {}
        for entry in entries:
            scale = float(entry.scale)
            members = entry.members
            drawn = [
                max(1, round(max(1, int(sizes.get(member, (1, 1))[0])) * scale))
                for member in members
            ]
            strip = sum(drawn) + gap * max(0, len(drawn) - 1)
            left = int(work.left) + max(0, (int(work.width) - strip) // 2)
            top = int(entry.top)
            height = int(entry.height or 0)
            for index, member in enumerate(members):
                natural_w = max(1, int(sizes.get(member, (1, 1))[0]))
                natural_h = max(1, int(sizes.get(member, (1, 1))[1]))
                drawn_h = max(1, round(natural_h * scale))
                rects[member] = Rect(
                    left,
                    top + max(0, (height - drawn_h) // 2),
                    natural_w,
                    natural_h,
                )
                zooms[member] = scale
                left += drawn[index] + gap

        surviving = [list(entry.members) for entry in entries if entry.members]
        return rects, zooms, surviving, evicted

    def row_layout(
        self,
        windows: list[WindowControl],
        work: Rect,
        *,
        recency: dict[WindowControl, int] | None = None,
    ) -> tuple[dict[WindowControl, Rect], dict[WindowControl, float], list[WindowControl]]:
        """Rects, zooms and the windows evicted for want of room, from the row engine."""
        rows = self.row_state_for(list(windows))
        sizes = {member: self._natural_size(member) for member in windows}
        rects, zooms, surviving, evicted = layout_rows(
            rows,
            sizes,
            work,
            gap=self._chrome(self.gap),
            min_zoom=float(self.min_zoom),
            recency=recency,
        )
        # The engine drops empty rows; the handler keeps the desktop invariant: an empty
        # window set settles on the single empty row instead of losing the structure.
        self._row_rows = surviving if surviving or windows else [[]]
        return rects, zooms, evicted

    def commit_row_layout(
        self,
        windows: list[WindowControl],
        work: Rect,
        snapshot: _SceneSnapshot | None = None,
        *,
        immediate: bool = False,
        immediate_windows: Iterable[WindowControl] | None = None,
        recency: dict[WindowControl, int] | None = None,
    ) -> list[WindowControl]:
        """Lay the rows out and move the windows there, animating unless told otherwise.

        Only windows whose position or scale actually changes are moved: re-committing an identical
        layout would restart every tween, which made a no-op drop look like a re-layout.

        Returns the windows the engine drained; the caller owns whatever draining them means.
        """
        rects, zooms, evicted = self.row_layout(windows, work, recency=recency)
        self._commit_geometry(
            rects,
            zooms,
            snapshot,
            immediate=immediate,
            immediate_windows=immediate_windows,
        )
        return list(evicted)

    def _commit_geometry(
        self,
        rects: dict[WindowControl, Rect],
        zooms: dict[WindowControl, float],
        snapshot: _SceneSnapshot | None,
        *,
        immediate: bool = False,
        immediate_windows: Iterable[WindowControl] | None = None,
    ) -> None:
        """Move windows to a solved geometry; unchanged ones are skipped.

        Only windows whose position or scale actually changes are moved: re-committing an
        identical layout would restart every tween, which made a no-op drop look like a
        re-layout. The engine solve and the row-local commit share this single placement path.
        """
        placements: dict[WindowControl, tuple[int, int]] = {}
        changed_zooms: dict[WindowControl, float] = {}
        for member, rect in rects.items():
            current = getattr(member, "rect", None)
            same_position = isinstance(current, Rect) and (
                int(current.x),
                int(current.y),
            ) == (int(rect.x), int(rect.y))
            target_zoom = float(zooms.get(member, 1.0))
            same_zoom = (
                abs(float(getattr(member, "zoom", 1.0) or 1.0) - target_zoom) < 1e-6
            )
            if same_position and same_zoom:
                continue
            placements[member] = (int(rect.x), int(rect.y))
            changed_zooms[member] = target_zoom
        if placements:
            self._apply_placements(
                placements,
                snapshot,
                immediate=immediate,
                immediate_windows=immediate_windows,
                zooms=changed_zooms,
            )

    def _border_edge_intent(
        self, window: WindowControl, drawn: Rect, work: Rect, aim: tuple[int, int], pad: int
    ) -> str | None:
        """Which work-area edge the dragged window's drawn border reaches.

        Contact is positional: the drawn box within ``pad`` of a work-area
        border counts as touching that edge. The desktop rules read the window's borders
        against the work-area borders -- left/right splice at the aimed row's ends, top/bottom
        open a row at that end.

        Top/bottom carry the arrival gate: a row band rests flush with the
        work-area edge by construction, so a border merely *being* at an edge must not open a
        row -- the window must have ARRIVED there during the drag. Left/right fire on contact
        alone: a centred row strip only reaches a side when the window was pushed to it, and
        re-inserting at the end it already occupies is a fixed point.

        Horizontal contact outranks vertical. A box contacting top and bottom
        at once resolves to the nearer vertical edge; a box contacting both sides resolves by
        the aim's side (the lateral ordering the aim already owns).
        """
        at_left = int(drawn.left) <= int(work.left) + pad
        at_right = int(drawn.right) >= int(work.right) - pad
        at_top = int(drawn.top) <= int(work.top) + pad
        at_bottom = int(drawn.bottom) >= int(work.bottom) - pad
        if at_left or at_right:
            if at_left and at_right:
                # The box spans the work width: the aim's side picks the end (the lateral
                # ordering the aim already owns everywhere else).
                edge = "left" if int(aim[0]) < int(work.centerx) else "right"
            else:
                edge = "left" if at_left else "right"
            # Arrival gate, the same principle as the vertical edges: a row that fits the
            # work width rests flush at both sides by construction, so a border merely
            # *being* at a side is not the push gesture -- and splicing a window back to the
            # end it already occupies is a fixed point that would blind the whole gesture
            # to the seam and band targets. The window must have ARRIVED at the side during
            # the drag; a construction-flush side falls through so a vertical contact can
            # still classify.
            if self._edge_arrived(window, work, pad, edge):
                return edge
        if not (at_top or at_bottom):
            return None
        if at_top and at_bottom:
            # Taller than the work area: the nearer vertical edge decides -- the border closer
            # to its work-area edge (smaller overshoot) wins. The gaps are overshoot magnitudes,
            # so comparing them directly (not signed) picks the nearer edge.
            top_gap = abs(int(drawn.top) - int(work.top))
            bottom_gap = abs(int(work.bottom) - int(drawn.bottom))
            edge = "top" if top_gap <= bottom_gap else "bottom"
        elif at_top:
            edge = "top"
        else:
            edge = "bottom"
        if not self._edge_arrived(window, work, pad, edge):
            return None
        return edge

    def _edge_arrived(self, window: WindowControl, work: Rect, pad: int, edge: str) -> bool:
        """Did the window ARRIVE at *edge* during this drag?

        The session-start border is the window's committed position when the drag began. A
        window that started flush at the edge (the top/bottom row bands rest flush by
        construction, and a row that fits the work width rests flush at both sides) has not
        arrived anywhere -- nudging it must not open a row or re-splice a fixed point.
        Without a session (a direct programmatic drop), contact counts as arrived.
        """
        session = self._drag_session_rects
        if session is None:
            return True
        committed = session.get(window)
        if not isinstance(committed, Rect):
            return True
        zooms = self._drag_session_zooms
        zoom = float(zooms.get(window, 1.0)) if zooms else 1.0
        natural_w, natural_h = self._natural_size(window)
        # ``display_rect`` is top-left anchored: the session-start drawn box.
        start_top = int(committed.y)
        start_bottom = int(committed.y) + max(1, round(float(natural_h) * zoom))
        start_left = int(committed.x)
        start_right = int(committed.x) + max(1, round(float(natural_w) * zoom))
        if edge == "top":
            return int(start_top) > int(work.top) + pad
        if edge == "bottom":
            return int(start_bottom) < int(work.bottom) - pad
        if edge == "left":
            return int(start_left) > int(work.left) + pad
        return int(start_right) < int(work.right) - pad

    def _apply_edge_intent_hysteresis(
        self, drawn: Rect, work: Rect, pad: int, raw_intent: str | None
    ) -> str | None:
        """Hold the vertical edge row-opening intent steady across a gesture (LAY-063).

        The edge intent is measured on the dragged window's drawn border, which follows the
        pointer, so a border oscillating across an edge's activation pad would flip the drop
        hint between "open a row at that edge" and the band/gap targets on every tick. Once a
        vertical edge contact latches, the intent persists while the border stays within
        ``pad + row_edge_release_margin`` of that edge; it releases only when the border moves
        past that margin or the opposite edge is contacted. Horizontal (left/right) intent is
        the reordering gesture and never participates: it passes through untouched so a
        horizontal splice neither sets nor clears the vertical latch.
        """
        if raw_intent in ("left", "right"):
            return raw_intent
        if raw_intent in ("top", "bottom"):
            # A fresh vertical contact (arrival gate satisfied): (re-)latch to it.
            self._drag_edge_latch = raw_intent
            return raw_intent
        latch = self._drag_edge_latch
        if latch is None:
            return raw_intent
        release = int(pad) + self._chrome(self.row_edge_release_margin)
        if latch == "top" and int(drawn.top) <= int(work.top) + release:
            return "top"
        if latch == "bottom" and int(drawn.bottom) >= int(work.bottom) - release:
            return "bottom"
        # The border moved decisively past the release margin: the latch releases and the
        # raw (band/gap) classification takes over again.
        self._drag_edge_latch = None
        return raw_intent

    def _seam_hit_extension(self, band_height: int) -> int:
        """How far the seam hit zone may reach into a band of ``band_height`` px.

        ``row_gap_hit_pad`` extends the seam hit zone into the bands above and below the
        gap so the insert-between-rows gesture is hittable without aiming at the bare
        ``gap`` strip. A band shorter than twice the pad would otherwise be consumed
        entirely by its neighbouring seams: every aim inside it would open a new row
        instead of joining it, so the join indicator (``"slot"``) could never be hit for
        a small window alone in its row. Clamping the extension keeps a minimum hittable
        join region (``row_join_minimum_hit_height``) around the band's centre; bands
        tall enough for the full pad are unchanged.
        """
        pad = self._chrome(self.row_gap_hit_pad)
        if pad <= 0:
            return 0
        budget = int(band_height) - self._chrome(self.row_join_minimum_hit_height)
        if budget <= 0:
            return 0
        return min(pad, budget // 2)

    def _aim_names_a_band_or_seam(
        self, aim_y: int, bands_before: list[tuple[int, int, list[WindowControl]]]
    ) -> bool:
        """Is the aim's y inside a row band or a seam hit zone?

        LAY-033 gives the logical mouse position ownership of the aim: the row whose band
        the coordinate is over, and the gap seam. This is the pure predicate that lets the
        vertical edge rule yield to a band/seam aim; the classification scan itself (which
        latches the gap zone and resolves anchors as side effects) runs afterwards in
        :meth:`row_plan`.
        """
        count = len(bands_before)
        for position in range(count):
            band_top, band_bottom, _members = bands_before[position]
            if band_top <= aim_y <= band_bottom:
                return True
            if position + 1 < count:
                lower_top, lower_bottom, _lower_members = bands_before[position + 1]
                if (
                    band_bottom - self._seam_hit_extension(band_bottom - band_top)
                    <= aim_y
                    <= lower_top + self._seam_hit_extension(lower_bottom - lower_top)
                ):
                    return True
        return False

    def _aim_within_edge_pad(
        self, aim_y: int, edge: str, work: Rect, pad: int
    ) -> bool:
        """Is the aim inside the activation pad of the contacted vertical edge?

        The edge gesture's activation zone is also where the pointer confirms the edge: an
        aim within the contacted edge's pad signals "open a row here", while an aim
        decisively inside a band or seam away from the pad names the join/insert target and
        the vertical rule yields to it (LAY-033 amends LAY-063). This keeps the edge
        row-opening gesture hittable at the edge (an aim a pad's width from the border is
        still an edge aim) while letting a deep band aim own the target -- the size-driven
        border contact of a tall window no longer hides the join highlight the pointer is
        asking for.
        """
        if edge == "top":
            return int(aim_y) <= int(work.top) + pad
        return int(aim_y) >= int(work.bottom) - pad

    def row_plan(
        self,
        window: WindowControl,
        drop_point: tuple[int, int],
        *,
        new_row: str | None = None,
        recency: dict[WindowControl, int] | None = None,
        commit: bool = False,
    ) -> tuple[dict[WindowControl, Rect], dict[WindowControl, float], list[WindowControl], Rect] | None:
        """Rows the drop would produce, plus their geometry.

        ``new_row`` is an explicit action rather than a gesture: ``"top"``/``"bottom"`` puts the
        window alone in a new row at that end whatever its own rect says; the snap action is that.

        Edge classification is the dragged window's border contact against the work area:
        left/right contact splices at the aimed row's ends, top/bottom contact
        opens a row at that end -- but only when the window ARRIVED at that edge during the
        drag, so a row resting flush at an edge does not re-open on a nudge.
        The drop coordinate itself is the logical mouse position (intent LAY-033): it owns the
        aimed row, the within-row order and the gap seam; the window's body centre is never
        consulted.

        The menu bar and task bar are optional chrome and take no part in it. With ``commit`` the
        resulting structure is stored; otherwise the caller is only previewing.
        """
        snapshot = self._scene_snapshot()
        # Visible windows only: a hidden window is not part of the layout, so it must not hold a
        # row or consume strip width (that pushed a centred row off-centre and left empty rows).
        windows = self._ordered_windows(False, snapshot)
        if window not in set(windows):
            return None
        work = self._work_area_rect(snapshot)
        if work.width <= 0 or work.height <= 0:
            return None
        self.row_state_for(list(windows))
        # Remember which row the user is aiming at *before* the dragged window is pulled out: taking
        # it out removes its row, which re-flows every band below, so a post-removal band lookup no
        # longer matches the layout the user is looking at. The aim is the logical mouse position,
        # never the in-flight window's position, so classification measures the committed geometry
        # with it taken out: a row holding only it then holds no band at all.
        bands_before = [
            (band.band_top, band.band_top + band.band_height, list(band.members))
            for band in self._committed_row_geometry(list(windows), dragged=window)
        ]

        # Take the window out of its row first: a drop moves it between rows, never duplicates it.
        rows = [list(row) for row in (self._row_rows or []) if row]
        for row in rows:
            row[:] = [member for member in row if member is not window]
        rows = [row for row in rows if row]

        live = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        # The dragged window's DRAWN box is the body every edge rule is measured on: the
        # desktop rules read the window's borders against the work-area borders, and
        # the drawn box is what the user sees (a scaled window's natural rect overhangs it).
        drawn = getattr(window, "display_rect", None)
        drawn = Rect(drawn) if isinstance(drawn, Rect) else Rect(live)
        # The logical mouse position is the sole drop coordinate (intent LAY-033): where the user
        # released is where the drop aims -- the window's body centre is never consulted.
        aim = (int(drop_point[0]), int(drop_point[1]))
        # Activation padding on every side: being *within* the pad of an edge counts as touching
        # it, and a row or gap is hit within the same tolerance of the drop coordinate.
        pad = self._chrome(max(int(self.gap), 28))
        # Edge classification is border contact against the work area: left/right
        # splice at the aimed row's ends, top/bottom open a row at that end -- but only when the
        # window ARRIVED at that edge during the drag, so a row resting flush at
        # an edge does not re-open on every nudge. The latched clamp-refusal set no longer feeds
        # classification: it survived a direction reversal within one gesture and force-opened
        # rows on a nudge.
        edge_intent = self._border_edge_intent(window, drawn, work, aim, pad)
        if new_row is None and self._drag_session_rects is not None:
            # LAY-063: hold the vertical edge intent steady across the live gesture, so a
            # border oscillating across the activation pad does not flip the drop hint
            # between the edge row and the band/gap targets on every tick.
            edge_intent = self._apply_edge_intent_hysteresis(drawn, work, pad, edge_intent)
        if (
            new_row is None
            and edge_intent in ("top", "bottom")
            and bands_before
            and self._aim_names_a_band_or_seam(int(aim[1]), bands_before)
            and not self._aim_within_edge_pad(int(aim[1]), edge_intent, work, pad)
        ):
            # LAY-033: the aim owns the target. The drawn box follows the pointer, so a
            # tall window's border rests on the vertical edge pad while the pointer is
            # still inside a row band or the seam zone -- the coordinate names the join/
            # insert target, and the vertical rule opens rows only when the aim does not
            # name one. An aim inside the contacted edge's activation pad still confirms
            # the edge gesture (open a row there), so the yield applies only away from it.
            # Without this the join hint never appears for the row the user points at.
            edge_intent = None
        # Record the lateral splice intent for the drop hint's inset cue: when the gesture
        # pushed toward a work-area side, the aimed row's centred strip may leave the landing
        # box short of that side. The latch reads this to paint a connector across the gap
        # (see ``_latch_drag_drop_indicator``) -- the layout is unchanged; only the cue sharpens.
        self._drag_lateral_edge = (
            edge_intent if (new_row is None and edge_intent in ("left", "right")) else None
        )
        at_top = new_row == "top" or (new_row is None and edge_intent == "top")
        at_bottom = new_row == "bottom" or (new_row is None and edge_intent == "bottom")
        # A horizontal contact is the reordering gesture and outranks the vertical edges:
        # the aim is pulled onto the nearest band so the splice has a row to go
        # into. An explicit new_row action is not a gesture and is never overridden.
        if new_row is None and edge_intent in ("left", "right"):
            at_top = at_bottom = False
            if bands_before:
                nearest = min(
                    bands_before,
                    key=lambda entry: abs((entry[0] + entry[1]) // 2 - int(aim[1])),
                )
                aim = (int(aim[0]), (nearest[0] + nearest[1]) // 2)
        if at_top:
            rows = [[window], *rows]
        elif at_bottom:
            rows = [*rows, [window]]
        else:
            # Which row was the user aiming at? Resolve it against the pre-removal bands, then find
            # that row's surviving anchor after the removal.
            aim_y_before = int(aim[1])
            anchor: WindowControl | None = None
            aimed_index_before: int | None = None
            gap_between = False
            # Gap first, with its padding: a band is hundreds of pixels tall, so testing the band
            # first meant the padded gap only applied inside the bare 16 px strip. Aiming near the
            # join between two rows now inserts there, which is what makes the gesture hittable.
            # The extension into each band is clamped by that band's height so a short band keeps
            # a hittable join region instead of being consumed by its neighbouring seams.
            anchor_side: str | None = None
            for position in range(len(bands_before) - 1):
                upper = bands_before[position]
                lower = bands_before[position + 1]
                upper_ext = self._seam_hit_extension(upper[1] - upper[0])
                lower_ext = self._seam_hit_extension(lower[1] - lower[0])
                if upper[1] - upper_ext <= aim_y_before <= lower[0] + lower_ext:
                    anchor = next((m for m in reversed(upper[2]) if m is not window), None)
                    anchor_side = "upper" if anchor is not None else None
                    if anchor is None:
                        anchor = next((m for m in lower[2] if m is not window), None)
                        anchor_side = "lower" if anchor is not None else None
                    aimed_index_before = position
                    gap_between = True
                    # Latch the seam hit zone: the drop hint paints a thin strip centred
                    # on this area (the zone itself is the hit area, unchanged).
                    zone_top = upper[1] - upper_ext
                    zone_bottom = lower[0] + lower_ext
                    self._drag_drop_gap_zone = (zone_top, max(1, zone_bottom - zone_top))
                    break
            if anchor is None:
                for position, (band_top, band_bottom, members) in enumerate(bands_before):
                    if band_top <= aim_y_before <= band_bottom:
                        anchor = next((m for m in members if m is not window), None)
                        aimed_index_before = position
                        break
            if anchor is not None:
                for position, row in enumerate(rows):
                    if any(member is anchor for member in row):
                        if gap_between:
                            # Aimed between two rows: a row of its own at the seam, never a
                            # join. The anchor side places the seam relative to the anchor's
                            # row: an upper anchor inserts after the upper row,
                            # a lower anchor inserts before the lower row -- both land at the
                            # seam, and neither falls through to a join.
                            if anchor_side == "upper":
                                rows.insert(position + 1, [window])
                            else:
                                rows.insert(position, [window])
                            break
                        # A left/right border contact is the horizontal gesture: pushing the
                        # window past the work area's side puts it at that end of the aimed row.
                        if edge_intent == "right":
                            at = len(row)
                        elif edge_intent == "left":
                            at = 0
                        else:
                            # Order by where the members are *drawn*, not by their natural rects:
                            # a scaled member's natural centre sits up to half a scaling-inset to
                            # the right of its drawn centre, which flipped left/right placement.
                            at = sum(
                                1
                                for member in row
                                if member is not window
                                and (
                                    d := getattr(member, "display_rect", None)
                                    or getattr(member, "rect", None)
                                )
                                is not None
                                and int(d.centerx) <= int(aim[0])
                            )
                        row.insert(at, window)
                        break
                else:
                    rows.insert(max(0, min(len(rows), aimed_index_before or 0)), [window])
                sizes = {member: self._natural_size(member) for member in windows}
                rects, zooms, surviving, evicted = self._plan_geometry(
                    windows, rows, work, sizes,
                    dragged=window, recency=recency,
                )
                if commit:
                    self._row_rows = surviving
                    # Consumed here too: this early return used to leave the gesture's blocked
                    # edges on the window, so the next drop inherited them and force-opened rows.
                    window._drag_blocked_edges = set()
                else:
                    # The local model latches the previewed structure on every classification
                    # path, not just the probe path, so a drop commits exactly what the gesture
                    # showed.
                    self._drag_preview_rows = [list(row) for row in surviving]
                return rects, zooms, evicted, work
            # Not aimed at a row: measure the surviving rows *after* removing the dragged window,
            # so band indices and row indices line up. Then classify the aim:
            #   inside a band      -> join that row, ordered by x;
            #   between two bands  -> a new row in that gap;
            #   below the last row -> a new row at the end.
            bands_now: list[tuple[int, int, int]]
            probe_rects: dict[WindowControl, Rect]
            probe_zooms: dict[WindowControl, float]
            # The local model classifies against the committed layout: a fresh solve would
            # re-flow the bands on every pointer motion and the aim target would dance
            # under the gesture. Bands come from the committed geometry with the dragged
            # window taken out, aligned to the post-removal rows.
            geometry = self._committed_row_geometry(list(windows))
            session_rects = self._drag_session_rects
            session_zooms = self._drag_session_zooms
            probe_rects = {}
            probe_zooms = {}
            bands_now = []
            pending = [
                (band, [m for m in band.members if m is not window])
                for band in geometry
            ]
            for index, row in enumerate(rows):
                match = next(
                    (
                        band_index
                        for band_index, (_band, remaining) in enumerate(pending)
                        if remaining and remaining == list(row)
                    ),
                    None,
                )
                if match is None:
                    continue
                _band, remaining = pending.pop(match)
                tops: list[int] = []
                bottoms: list[int] = []
                for member in remaining:
                    rect = (
                        session_rects.get(member)
                        if session_rects is not None
                        else None
                    )
                    if not isinstance(rect, Rect):
                        rect = self._layout_reference_rect(member)
                    if session_zooms is not None:
                        zoom = float(session_zooms.get(member, 1.0))
                    else:
                        zoom = float(getattr(member, "zoom", 1.0) or 1.0)
                    probe_rects[member] = Rect(rect)
                    probe_zooms[member] = zoom
                    tops.append(int(rect.top))
                    bottoms.append(
                        int(rect.top)
                        + max(1, round(max(1, int(rect.height)) * zoom))
                    )
                bands_now.append((min(tops), max(bottoms), index))
            aim_y = int(aim[1])
            joined = False
            for band_top, band_bottom, index in bands_now:
                if band_top <= aim_y <= band_bottom:
                    at = sum(
                        1
                        for member in rows[index]
                        if member in probe_rects
                        and int(probe_rects[member].left)
                        + round(
                            float(probe_rects[member].width)
                            * float(probe_zooms.get(member, 1.0))
                        )
                        / 2
                        <= int(aim[0])
                    )
                    rows[index].insert(at, window)
                    joined = True
                    break
            if not joined:
                insert_at = next(
                    (index for band_top, _bottom, index in bands_now if aim_y < band_top),
                    len(rows),
                )
                rows.insert(insert_at, [window])

        sizes = {member: self._natural_size(member) for member in windows}
        rects, zooms, surviving, evicted = self._plan_geometry(
            windows,
            rows,
            work,
            sizes,
            dragged=window,
            recency=recency,
        )
        if commit:
            self._row_rows = surviving
            self._drag_preview_rows = None
            # Consumed: a later drag must not inherit this gesture's edges.
            window._drag_blocked_edges = set()
        else:
            # Previewing: keep the plan where a probe (or a person reading the trace) can compare
            # it with what the drop actually commits.
            self._drag_preview_rows = [list(row) for row in surviving]
        return rects, zooms, evicted, work

    def row_bands(
        self, windows: list[WindowControl], work: Rect
    ) -> list[tuple[int, int, list[WindowControl]]]:
        """Each row as ``(top, bottom, members)``, measured on the *drawn* boxes.

        Bands come from the committed layout: they must not dance while the preview re-solves
        on every pointer motion, and a drop without a preview must read the same committed
        bands the gesture saw. With no session active the committed geometry falls back to
        reference rects + live zoom.
        """
        geometry = self._committed_row_geometry(list(windows))
        return [
            (band.band_top, band.band_top + band.band_height, list(band.members))
            for band in geometry
        ]

    def row_drop(
        self,
        window: WindowControl,
        drop_point: tuple[int, int] | None = None,
        *,
        recency: dict[WindowControl, int] | None = None,
        immediate: bool = True,
        new_row: str | None = None,
    ) -> list[WindowControl]:
        """Place *window* by the row rules and commit the result; returns what was drained.

        All classification lives in :meth:`row_plan` so the preview and the commit cannot disagree:
        an edge opens a row at that end, a band joins that row, the space between two bands opens a
        row in that gap, and below the last row appends one.
        """
        snapshot = self._scene_snapshot()
        windows = self._ordered_windows(False, snapshot)
        # The dropped window is the one the user is working with: it takes focus, and focus order is
        # what per-row eviction uses to decide who gives way.
        self.focused_window = window
        record_focus = getattr(self, "_record_focus", None)
        if callable(record_focus):
            record_focus(window, list(windows))
        if drop_point is None:
            rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
            drop_point = (int(rect.centerx), int(rect.centery))
        return self._commit_row_drop_local(
            window,
            drop_point,
            recency=recency,
            immediate=immediate,
            new_row=new_row,
            snapshot=snapshot,
        )

    def _commit_row_drop_local(
        self,
        window: WindowControl,
        drop_point: tuple[int, int],
        *,
        recency: dict[WindowControl, int] | None,
        immediate: bool,
        new_row: str | None,
        snapshot: _SceneSnapshot | None,
    ) -> list[WindowControl]:
        """Commit a drop with the row-local reaction; returns what was drained.

        The latch is the single source: when the preview was showing a plan, the drop
        commits exactly its structure and geometry -- no engine solve runs on this path, so a
        drop cannot disagree with what the gesture displayed. Without a preview the local
        reaction derives from the committed geometry (``row_state_for`` bootstraps a fresh
        scene). Drain stays per-row through the existing closer path (LAY-034); the plan
        geometry already excludes evicted members, so no re-solve follows the drain.
        """
        work = self._work_area_rect(snapshot)
        plan: tuple[dict[WindowControl, Rect], dict[WindowControl, float], list[WindowControl], Rect] | None = None
        previewed = self._drag_preview_rows
        if previewed and new_row is None and work.width > 0 and work.height > 0:
            latched = self._drag_preview_plan
            if latched is not None:
                rects, zooms, evicted, latched_work = latched
                self._row_rows = [list(row) for row in previewed]
                plan = (rects, zooms, evicted, latched_work)
        if plan is None:
            plan = self.row_plan(
                window, drop_point, new_row=new_row, recency=recency, commit=True
            )
        if plan is None:
            return []
        rects, zooms, evicted, work = plan
        self._drag_preview_rows = None
        self._drag_preview_plan = None
        self._drag_drop_gap_zone = None
        self._drag_edge_latch = None
        self._drag_lateral_edge = None
        # The committed-geometry source must not survive the gesture: the next drag session
        # re-captures from the fresh committed rects/zooms, never a stale pre-drag snapshot.
        self._drag_session_rects = None
        self._drag_session_zooms = None
        self._commit_geometry(rects, zooms, snapshot, immediate=immediate)
        if evicted and bool(getattr(self, "auto_drain_enabled", False)):
            closer = getattr(self.app, "close_window_for_layout_drain", None)
            if callable(closer):
                for victim in evicted:
                    closer(victim)
        return evicted

    def arrange_windows_during_drag(
        self,
        window: WindowControl,
        pointer_point: tuple[int, int],
        *,
        include_hidden: bool = False,
        show_scale: bool = True,
    ) -> None:
        """Live drag preview: move the peers to where the drop would put them.

        The dragged window keeps following the pointer, so only its *scale* is previewed. The
        preview uses the same row plan the drop will commit, so what you see is what lands.
        """
        # The hint is display state for the live gesture: recompute it from the current input
        # every tick, so an early-out tick (disabled tiling, a window that left the scene, a
        # degenerate work area) shows no stale hint.
        self._drag_drop_indicator = None
        self._drag_drop_gap_zone = None
        if not self.enabled:
            return
        snapshot = self._scene_snapshot()
        windows = self._ordered_windows(bool(include_hidden), snapshot)
        if not windows or window not in set(windows):
            self.reset_drag_preview()
            # The dragged window left the scene: no gesture can end in a drop, so no
            # latched preview may survive for a later gesture to inherit.
            self._drag_preview_rows = None
            self._drag_preview_plan = None
            return
        work = self._work_area_rect(snapshot)
        if work.width <= 0 or work.height <= 0:
            return
        self._ensure_drag_session(windows)
        plan = self.row_plan(window, pointer_point, commit=False)
        if plan is None:
            return
        rects, zooms, _evicted, _work = plan
        peers: dict[WindowControl, tuple[int, int]] = {}
        for member, rect in rects.items():
            if member is window:
                continue
            current = getattr(member, "rect", None)
            same_position = isinstance(current, Rect) and (
                int(current.x),
                int(current.y),
            ) == (int(rect.x), int(rect.y))
            # A peer whose scale changes needs to be moved too: skipping it on position alone left
            # it snapping to the new size on the frame its position finally changed.
            target_zoom = float(zooms.get(member, 1.0))
            same_zoom = (
                abs(float(getattr(member, "zoom", 1.0) or 1.0) - target_zoom) < 1e-6
            )
            if same_position and same_zoom:
                continue
            peers[member] = (int(rect.x), int(rect.y))
        if peers:
            self._apply_placements(
                peers,
                snapshot,
                immediate=False,
                skip_windows={window},
                zooms={member: zooms[member] for member in peers if member in zooms},
            )
        # Show the dragged window at the size the solution gives it, and do it about the *grabbed
        # point*: the drawing is top-left anchored, so a plain zoom change slides the title out
        # from under the pointer. Keeping the grab fraction fixed under the pointer means the
        # window shrinks/grows around the spot you are holding, which is both what you expect to
        # see and the scale the slot will actually give it.
        if show_scale and self.zoom_to_fit and window in zooms:
            self._animate_dragged_zoom_at_grab(
                window, max(float(self.min_zoom), float(zooms[window]))
            )
        self._drag_preview_window = window
        self._drag_preview_rects = {
            member: Rect(rect) for member, rect in rects.items() if member is not window
        }
        # The local model commits the previewed geometry as-is: the latch carries
        # structure *and* geometry into the drop, so no engine solve can diverge from it.
        self._drag_preview_plan = (
            {member: Rect(rect) for member, rect in rects.items()},
            {member: float(zoom) for member, zoom in zooms.items()},
            list(_evicted),
            _work,
        )
        # The drop hint is derived from this same plan, so it can never disagree with
        # where the drop actually lands.
        self._latch_drag_drop_indicator(window, rects, zooms, _work)

    def _ensure_drag_session(self, windows: list[WindowControl]) -> None:
        """Capture each window's committed position once per drag session."""
        if self._drag_session_rects is not None and set(self._drag_session_rects) == set(windows):
            return
        # A fresh gesture: no edge intent is latched yet (LAY-063).
        self._drag_edge_latch = None
        self._drag_lateral_edge = None
        rects: dict[WindowControl, Rect] = {}
        for window in windows:
            target = getattr(window, "_window_tiling_target_rect", None)
            width, height = self._natural_size(window)
            rects[window] = (
                Rect(int(target.x), int(target.y), width, height)
                if isinstance(target, Rect)
                else self._natural_rect(window)
            )
        self._drag_session_rects = rects
        self._drag_session_zooms = {
            window: float(getattr(window, "zoom", 1.0) or 1.0) for window in windows
        }

    def reset_drag_preview(self) -> None:
        """Forget the drag session and the preview diagnostics.

        The session must not outlive the gesture: a stale session is what makes the next
        drag stop following the pointer. The latched preview (rows *and* plan) deliberately
        survives: the drop runs right after this reset and commits exactly the plan the
        preview was showing. Clearing the plan here left the commit with rows but
        no plan, so it re-planned over preview-moved geometry and the drop disagreed with
        the gesture. The commit consumes the latch; the next gesture's press clears any
        leftover (a gesture that ended without a drop).
        """
        self._drag_preview_window = None
        self._drag_preview_rects = None
        # _drag_preview_rows and _drag_preview_plan are deliberately NOT cleared here (see
        # the docstring): they are consumed by the commit and cleared when the next drag
        # begins.
        self._drag_session_rects = None
        self._drag_session_zooms = None
        # The drop hint dies with the gesture: it is display state for the live drag, and
        # the commit consumes the plan latch, not the hint.
        self._drag_drop_indicator = None
        self._drag_drop_gap_zone = None
        # The edge-intent latch dies with the gesture too (LAY-063): a later gesture must not
        # inherit this one's edge classification.
        self._drag_edge_latch = None
        self._drag_lateral_edge = None

    def drag_drop_indicator(self) -> DropIndicator | None:
        """The visual drop hint for the live drag, or ``None`` when there is none.

        Derived from the same plan the drop would commit (see
        ``arrange_windows_during_drag``), so the hint can never disagree with the
        landing. ``None`` outside a live drag session/preview.
        """
        return self._drag_drop_indicator

    def _thin_row_indicator_rect(self, rect: Rect) -> Rect:
        """Thin a row drop pad vertically: a fixed-height strip centred on *rect*.

        The ``"row"`` pad shows where a new row would open without covering the whole
        band: it keeps the rect's horizontal extent and centres a strip of
        ``row_drop_indicator_height`` on its vertical middle. A rect already thinner
        than the pad height is kept as-is (never inflated).
        """
        height = int(rect.height)
        thin = max(1, min(height, self._chrome(self.row_drop_indicator_height)))
        top = int(rect.y) + (height - thin) // 2
        return Rect(int(rect.x), top, int(rect.width), thin)

    def _latch_drag_drop_indicator(
        self,
        window: WindowControl,
        rects: dict[WindowControl, Rect],
        zooms: dict[WindowControl, float],
        work: Rect,
    ) -> None:
        """Compute and latch the drop hint from the preview plan.

        A row that holds only the dragged window is a row the gesture opens (a join
        always leaves the window beside at least one member): the hint is then a thin
        work-area-width strip centred on that row's band (``row_drop_indicator_height``
        thick, not the full band). Anything else lands inside an existing
        row, and the hint is the window's own landing box -- the plan rect scaled by the
        plan zoom, top-left anchored (the drawn frame, matching ``display_rect``).

        When the landing is a slot and the gesture pushed toward a lateral work-area
        side (``_drag_lateral_edge``), the hint also reports how far the landing box
        falls short of that side (``inset_edge``/``inset_px``), so the panel can paint
        a connector across the gap and the shortfall reads as intended.
        """
        rect = rects.get(window)
        if not isinstance(rect, Rect):
            self._drag_drop_indicator = None
            return
        # An insert-between-rows aim latches its seam hit zone: the hint is then a thin
        # strip centred on the area the gesture hits -- the hit zone itself stays the
        # full padded seam, only the painted hint thins. "What you see is where you hit."
        gap_zone = self._drag_drop_gap_zone
        if gap_zone is not None:
            zone_top, zone_height = gap_zone
            top = max(int(work.y), int(zone_top))
            bottom = min(int(work.y + work.height), int(zone_top + zone_height))
            if bottom > top:
                self._drag_drop_indicator = DropIndicator(
                    self._thin_row_indicator_rect(
                        Rect(int(work.x), int(top), int(work.width), int(bottom - top))
                    ),
                    "row",
                )
                return
        zoom = float(zooms.get(window, 1.0))
        drawn_h = max(1, round(float(rect.height) * zoom))
        opens_row = any(
            len(row) == 1 and any(member is window for member in row)
            for row in (self._drag_preview_rows or [])
        )
        if opens_row:
            self._drag_drop_indicator = DropIndicator(
                self._thin_row_indicator_rect(
                    Rect(int(work.x), int(rect.y), int(work.width), drawn_h)
                ),
                "row",
            )
        else:
            landing = Rect(
                int(rect.x),
                int(rect.y),
                max(1, round(float(rect.width) * zoom)),
                drawn_h,
            )
            # Sharpen the lateral-splice cue (Option C of the right-edge-splice analysis):
            # the gesture pushed toward a work-area side, but the aimed row's centred strip
            # leaves the landing box short of it. Report the inset so the panel paints a
            # connector across the gap -- the shortfall reads as the intended landing, not a
            # missed target. The layout is unchanged; only the cue sharpens.
            inset_edge: str | None = None
            inset_px = 0
            lateral = self._drag_lateral_edge
            if lateral == "right":
                inset_px = int(work.right) - int(landing.right)
                if inset_px > 0:
                    inset_edge = "right"
            elif lateral == "left":
                inset_px = int(landing.left) - int(work.left)
                if inset_px > 0:
                    inset_edge = "left"
            self._drag_drop_indicator = DropIndicator(
                landing, "slot", inset_edge, max(0, inset_px)
            )

    # ------------------------------------------------------------------
    # Public: misc
    # ------------------------------------------------------------------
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
