"""Window tiling for the ui framework.

Layout model
------------
* **One grid, no overlap.** Windows are packed into rows (new row when the next
  window does not fit the work area width); rows stack with ``gap`` and never
  overlap. The grid is centred vertically when it fits and top-aligned when it
  does not.
* **Focus zoom.** The currently focused window is the *main* window: it keeps
  its natural (100%) size. Every other window is packed at a smaller scale --
  the largest scale that still fits. Rows/shelves are preferred whenever they
  can fit; a main-window-plus-stacked-column arrangement is only a fallback for
  sets whose rows would force peers below ``min_zoom``. When the set already
  fits at natural sizes nothing shrinks. If peers would have to drop below
  ``min_zoom`` the solver falls back to the uniform fit / workspace model below.
  Edge drops first retry at ``drop_min_zoom`` before any automatic drain,
  because a forced top/bottom row is more constrained than a normal raise.
* **Zoom to fit (fallback).** When a focused solution cannot fit, windows keep
  their *natural* sizes for packing and the whole grid is uniformly scaled by
  one factor (``last_zoom``). The scale is applied through the graphics
  pipeline, so window contents and chrome scale with the boxes.
* **Overflow.** A grid taller than the work area top-aligns and extends below it;
  ``last_overflow`` reports the excess so the application can scroll or zoom
  instead of the layout silently overlapping rows.
* **Workspaces.** Only when a fitted collection would zoom below ``min_zoom``
  (0.35) are rows split into workspaces. Each workspace is an independent grid;
  one is current, and windows outside it are marked ``_workspace_hidden`` so the
  scene neither draws nor hit-tests them. A window that becomes visible joins the
  *current* workspace.
* **Ordering.** The packing order is the scene order. Lowering a window moves it
  to the front of that order; dropping resolves an insertion anchor and splices
  the dragged window into the existing order, so peers keep their relative order.
* **Spaces.** Screen space is what the OS, pointer capture and cursor use; window
  space is the natural coordinates a window lays out in. Every conversion goes
  through ``app/view_transform.py`` (``ViewTransform``); nothing else may apply a
  zoom by hand.

Animation: drags/drops use ``WINDOW_TILING_ANIMATION_DURATION_SECONDS``; open and
close re-solves use the shorter visibility duration.
"""

from __future__ import annotations

import contextlib
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from math import isqrt
from time import monotonic

from pygame import Rect

from .row_layout import add_row, insert_in_row, layout_rows, remove_window, row_of
from .shelf_packing import (
    Layout,
    Page,
    RowBand,
    has_illegal_cross_page_overlap,
    has_same_page_overlap,
    isolated_windows,
    pack_pages,
    solve,
    solve_focus,
    spatial_rows,
)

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

    windows: tuple[object, ...]
    chrome_top: int
    task_panel: Rect | None
    z_rank: dict[object, int]


class WindowLayoutHandler:
    """Arrange window-like scene nodes into a non-overlapping, centered tiling.

    The layout is a *level-oriented shelf packing* (Coffman et al. 1980,
    "Performance Bounds for Level-Oriented Two-Dimensional Packing Algorithms";
    Baker & Schwarz 1983, "Shelf Algorithms for Two-Dimensional Packing").
    Windows keep their own size; they are packed left-to-right into rows
    (shelves). When a row no longer fits horizontally a new shelf is opened, and
    when a shelf no longer fits vertically within the work area a new *page*
    (bin) is started. Pages share the same centered region of the work area and
    are stacked in z-order, giving the "layers on top of each other" behaviour
    used for overflow. Each shelf is centered horizontally and each page is
    centered vertically, producing balanced rows/columns.

    Packing consumes window *sizes* only, never positions, so a plain re-tile is
    position independent and therefore idempotent. Windows tween to their
    computed targets unless an immediate move is requested. All public method
    signatures and the window attribute contract
    (``_window_tiling_target_rect`` / ``_window_tiling_animating``) are preserved
    so existing callers and visual transitions continue to work.
    """

    def __init__(self, app, scene=None) -> None:
        self.app = app
        self.scene = scene
        self.enabled = False
        #: Window pinned to the top row by an explicit top-snap action.
        self.pinned_first_row_window = None
        self._clock = monotonic
        self.animation_stagger_seconds: float = WINDOW_TILING_ANIMATION_STAGGER_SECONDS
        self.animation_stagger_max_seconds: float = (
            WINDOW_TILING_ANIMATION_MAX_STAGGER_SECONDS
        )
        self.gap = 16
        self.padding = 16
        #: The row structure of the replacement engine: an ordered list of rows, each a list of
        #: windows side by side. ``None`` means "not built yet" (the next layout derives it).
        self._row_rows: list[list[object]] | None = None
        #: The row layout engine (see docs/row_layout.md). Rows are first-class: each scales its
        #: members to fit the work-area width, and a row that cannot fit drains its own oldest
        #: member. Drops use it today; the plain relayout path flips over once the 29 remaining
        #: behaviour tests are re-derived (z-order, hiding, drain, focus removal).
        self.row_engine: bool = False
        self.avoid_task_panel = True
        # Most recent committed page layering, exposed for diagnostics/tests.
        self._last_solve_layers: list[list[object]] | None = None
        # Latched drag-preview slot (see ``arrange_windows_during_drag``).
        self._drag_preview_window: object | None = None
        self._drag_preview_plan: tuple | None = None
        self._drag_preview_rects: dict[object, Rect] | None = None
        # Committed positions captured when a drag session starts. The drop
        # commit resolves its slot against these, so preview positions cannot
        # move the resolved slot.
        self._drag_session_rects: dict[object, Rect] | None = None
        # Render zoom captured at drag start, restored by an undone preview.
        self._drag_session_zooms: dict[object, float] | None = None
        # The committed layer layout at drag start, restored by a drop that
        # lands on the dragged window's own slot.
        self._drag_session_layers: list[list[object]] | None = None
        # Windows visible at the previous solve, for the visibility delta.
        self._last_visible_windows: set[object] = set()
        # Windows whose row was established by a show and that have not been
        # hidden since. They stay free from row preservation across visibility
        # reflows and drag/drop solves, so a later set change re-tiles them.
        self._recently_shown: set[object] = set()
        # Focus recency, oldest first: layout drain closes from the front.
        self._focus_history: list[object] = []
        # Automatic drain: when the focused layout cannot fit, close the oldest
        # focused task-bar windows until it does.
        self.auto_drain_enabled: bool = True
        # Pixels by which the single row grid exceeds the work area (0 when it
        # fits). The layout never overlaps rows; the app can scroll/zoom the
        # overflow instead.
        self.last_overflow: int = 0
        # Scale applied to the non-focused windows in a focused solve, or the
        # uniform factor in the fallback solve (1.0 = natural). The focused
        # window itself is always 1.0.
        self.last_zoom: float = 1.0
        # The main (focused) window: 100% size, peers shrink around it. Resolved
        # from explicit raise/visibility intent, then the scene's active window.
        self.focused_window: object | None = None
        # Focus zoom is the default layout model; disable to restore uniform
        # zoom-to-fit for every window.
        self.focus_zoom_enabled: bool = True
        # Master switch for fitting: when off, windows keep natural sizes and
        # overflow instead of shrinking. Focus zoom also requires it.
        self.zoom_to_fit: bool = True
        # Lowest scale a non-focused window may be shrunk to (focused tiling).
        # Below this the layout falls back to workspace pagination.
        self.min_zoom: float = 0.35
        # Edge drops may shrink peers further than normal tiling before they are
        # allowed to drain windows: a top/bottom drop constrains the arrangement
        # much more than a raise, and shrinking is less destructive than closing.
        self.drop_min_zoom: float = 0.15
        # Workspaces: fitted row groups when one grid would zoom too small.
        self.current_workspace: int = 0
        self.last_workspace_count: int = 1
        self._workspace_of: dict[object, int] = {}

    # ------------------------------------------------------------------
    # Scene traversal / window discovery
    # ------------------------------------------------------------------
    def _bound_scene(self):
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
        windows: list[object] = []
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

    def _scene_layout_snapshot(self) -> _SceneSnapshot:
        """Backwards-compatible name for :meth:`_scene_snapshot`."""
        return self._scene_snapshot()

    # ------------------------------------------------------------------
    # Window order (scene-graph traversal order)
    # ------------------------------------------------------------------
    def _ordered_windows(
        self, include_hidden: bool, snapshot: _SceneSnapshot | None = None
    ) -> list[object]:
        """Layout members in scene (z) order — the layout order *is* the z-order.

        Pages are overflow layers derived from this single order, so a page holds
        a contiguous band of the stack and later pages draw in front.
        """
        windows = list(snapshot.windows) if snapshot is not None else list(self._scene_snapshot().windows)
        if include_hidden:
            return windows
        return [window for window in windows if getattr(window, "visible", False)]

    def _visible_windows(self) -> list[object]:
        """Visible windows in scene (z) order — the stacking order."""
        return [
            window
            for window in self._scene_snapshot().windows
            if getattr(window, "visible", False)
        ]

    def visible_windows_snapshot(self) -> tuple[object, ...]:
        """Return visible windows in scene-graph order."""
        return tuple(self._visible_windows())

    # ------------------------------------------------------------------
    # Focused (main) window resolution
    # ------------------------------------------------------------------
    @staticmethod
    def _last_in_order(candidates, windows: list[object]) -> object | None:
        """Last candidate in layout (z) order, for deterministic set picks."""
        pool = set(candidates)
        hit = None
        for window in windows:
            if window in pool:
                hit = window
        return hit

    def _focus_layout_fits(
        self, windows: list[object], work: Rect, *, allow_column: bool = True
    ) -> bool:
        """True when the focused layout can place the whole set without draining."""
        if len(windows) < 2 or self.focused_window is None:
            return True
        rects = {window: self._natural_rect(window) for window in windows}
        return (
            solve_focus(
                windows,
                rects,
                work,
                int(self.gap),
                self.focused_window,
                None,
                min_zoom=self.min_zoom,
                allow_column=allow_column,
            )
            is not None
        )

    def _drain_candidates(
        self, windows: list[object], focus: object | None
    ) -> list[object]:
        """Visible windows eligible for drain, oldest focus first (excluding focus)."""
        pool = set(windows)
        candidates: list[object] = []
        seen: set[int] = set()
        for window in self._focus_history:
            if window in pool and window is not focus and id(window) not in seen:
                candidates.append(window)
                seen.add(id(window))
        for window in windows:
            if window is not focus and id(window) not in seen:
                candidates.append(window)
                seen.add(id(window))
        return candidates

    def _close_drain_victim(self, window: object) -> bool:
        closer = getattr(self.app, "close_window_for_layout_drain", None)
        if not callable(closer):
            return False
        try:
            handled = bool(closer(window))
        except Exception:  # noqa: BLE001 - a failing closer must not break layout
            return False
        if not handled:
            return False
        return not bool(getattr(window, "visible", True))

    def _drop_layout_fits(
        self,
        window: object,
        windows: list[object],
        point: tuple[int, int],
        work: Rect,
        z_rank: dict[object, int] | None,
        *,
        min_zoom: float,
        pin_first_row: bool = False,
    ) -> bool:
        """True when the forced edge-drop arrangement fits at ``min_zoom``."""
        rects = self._drop_rects(windows, window)
        others = [other for other in windows if other is not window]
        order, forced = self._insertion_plan_for_drop(
            window,
            point,
            others,
            rects,
            z_rank,
            work=work,
            pin_first_row=pin_first_row,
        )
        return (
            solve_focus(
                order,
                rects,
                work,
                int(self.gap),
                window,
                forced,
                min_zoom=min_zoom,
                allow_column=False,
                balance_counts=False,
            )
            is not None
        )

    def _work_area_rect(self, snapshot: _SceneSnapshot | None = None) -> Rect:
        if snapshot is None:
            snapshot = self._scene_snapshot()
        bounded_area_rect = getattr(self.app, "bounded_area_rect", None)
        if callable(bounded_area_rect):
            rect = Rect(bounded_area_rect())
        else:
            rect = self._work_area_rect_without_bounds(snapshot)
        rect.inflate_ip(-(self.padding * 2), -(self.padding * 2))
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
        window: object,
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
        if max_left < min_left:
            clamped_x = min_left
        else:
            clamped_x = max(min_left, min(clamped_x, max_left))
        if max_top < top_limit:
            clamped_y = top_limit
        else:
            clamped_y = max(top_limit, min(clamped_y, max_top))
        return (int(clamped_x), int(clamped_y))

    def _clamp_target(
        self,
        window: object,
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
        self, window: object, target_x: int, target_y: int, *, duration: float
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
        except Exception:  # noqa: BLE001 - a failing scheduler must not break layout
            handle = None

        queued = handle is not None
        if queued and hasattr(handle, "is_complete"):
            try:
                queued = not bool(handle.is_complete)
            except Exception:  # noqa: BLE001 - an unreadable handle counts as queued
                queued = True
        if not queued:
            # The scheduler did not queue the motion: land on the target now.
            self._apply_placement_now(window, end_x, end_y)

    def _reanchor_dragged_window(self, window: object) -> None:
        """Put the grabbed titlebar point back under the pointer after a zoom change.

        The window is drawn scaled about its centre, so a rescale slides the grabbed point. The
        correction runs once, when the zoom has settled: doing it per motion event chased a zoom
        that was still animating, which drifted.
        """
        fraction = getattr(window, "_drag_grab_fraction", None)
        pointer = getattr(window, "_drag_grab_pointer", None)
        if fraction is None or pointer is None:
            return
        display = getattr(window, "display_rect", None)
        if not isinstance(display, Rect) or display.width <= 0 or display.height <= 0:
            return
        # ``display_rect`` is the single screen-space transform: top-left anchored, scaled.
        shown_left = int(display.left)
        shown_top = int(display.top)
        width = int(display.width)
        height = int(display.height)
        aim_x = shown_left + float(fraction[0]) * float(width)
        aim_y = shown_top + float(fraction[1]) * float(height)
        dx = round(float(pointer[0]) - aim_x)
        dy = round(float(pointer[1]) - aim_y)
        if dx == 0 and dy == 0:
            return
        move_by = getattr(window, "move_by", None)
        if callable(move_by):
            move_by(dx, dy)

    def _animate_window_zoom_only(
        self, window: object, target_zoom: float, *, duration: float = 0.12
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
            self._reanchor_dragged_window(window)

        try:
            tweens.tween_fn(
                float(duration), _apply, easing="ease_in_out", on_complete=_finish, tag=tag
            )
        except Exception:  # noqa: BLE001 - a failing scheduler must not break layout
            self._set_window_zoom(window, target)
            self._reanchor_dragged_window(window)

    def _animate_window_scale_and_move(
        self,
        window: object,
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

        start_rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        start_zoom = float(getattr(window, "zoom", 1.0) or 1.0)
        if not bool(getattr(window, "_window_zoom_animating", False)):
            # Freeze the render reference at the tween's start scale so the
            # window can keep drawing with visuals cached at rest.
            setattr(window, "_window_zoom_animation_reference", start_zoom)
            setattr(window, "_zoom_canvas_token", None)
        setattr(window, "_window_zoom_animation_target", float(target_zoom))
        setattr(window, "_window_zoom_warm_at", float(warm_at))
        move_by = getattr(window, "move_by", None)
        last = [int(start_rect.x), int(start_rect.y)]
        last_zoom = [start_zoom]
        finished = [False]
        setattr(window, "_window_tiling_animating", True)
        # Tell the window to draw from a natural-size buffer while the scale is
        # changing; per-frame re-rasterisation of its controls is the hot spot.
        setattr(window, "_window_zoom_animating", True)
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
            setattr(window, "_window_tiling_animating", False)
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
            except Exception:  # noqa: BLE001 - a failing scheduler must not break layout
                handle = None
            queued = handle is not None
            if queued and hasattr(handle, "is_complete"):
                try:
                    queued = not bool(handle.is_complete)
                except Exception:  # noqa: BLE001 - an unreadable handle counts as queued
                    queued = True
            queued_any = queued_any or queued
        if not queued_any:
            self._set_window_zoom(window, float(target_zoom))
            self._apply_placement_now(window, target_x, target_y)

    def _apply_placement_now(self, window: object, target_x: int, target_y: int) -> None:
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
    def _clear_zoom_animation_state(window: object) -> None:
        """Return a window to the crisp native zoom draw."""
        setattr(window, "_window_zoom_animating", False)
        setattr(window, "_window_zoom_animation_reference", None)
        setattr(window, "_window_zoom_animation_target", None)
        setattr(window, "_window_zoom_warm_at", None)
        setattr(window, "_zoom_canvas_token", None)

    def _note_animation_started(self, window: object, duration: float) -> None:
        """Remember when this window's current layout tween will finish."""
        if duration > 0.0:
            setattr(
                window,
                "_window_tiling_animation_deadline",
                float(self._clock()) + float(duration),
            )
        else:
            setattr(window, "_window_tiling_animation_deadline", None)

    def _remaining_animation_seconds(self, window: object) -> float | None:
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
    def _clear_animation_deadline(window: object) -> None:
        setattr(window, "_window_tiling_animation_deadline", None)

    def _cancel_window_motion(self, window: object) -> None:
        tweens = getattr(self.app, "tweens", None)
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(f"window_tiling:{id(window)}")
        # A cancelled size tween leaves the live scale where it stopped; draw it
        # natively again rather than through the animation buffer.
        self._clear_zoom_animation_state(window)
        self._clear_animation_deadline(window)

    @staticmethod
    def _set_window_tiling_target(window: object, target_x: int, target_y: int) -> None:
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        window._window_tiling_target_rect = Rect(int(target_x), int(target_y), int(rect.width), int(rect.height))

    @staticmethod
    def _full_window_rect(window: object) -> Rect:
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

    def _natural_size(self, window: object) -> tuple[int, int]:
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

    def _natural_rect(self, window: object) -> Rect:
        """Live position with the window's natural (unzoomed) size."""
        rect = self._full_window_rect(window)
        width, height = self._natural_size(window)
        return Rect(int(rect.x), int(rect.y), width, height)

    @staticmethod
    def _set_window_zoom(window: object, zoom: float) -> None:
        """Set the render zoom; the window keeps its natural size and contents."""
        current = float(getattr(window, "zoom", 1.0) or 1.0)
        if abs(current - float(zoom)) < 1e-6:
            return
        window.zoom = float(zoom)
        invalidate = getattr(window, "invalidate", None)
        if callable(invalidate):
            invalidate()
        # Keep the grabbed titlebar point under the pointer across every zoom change, including
        # instant ones (tween-driven changes are corrected on completion as well).
        fraction = getattr(window, "_drag_grab_fraction", None)
        pointer = getattr(window, "_drag_grab_pointer", None)
        display = getattr(window, "display_rect", None)
        if fraction is None or pointer is None or not isinstance(display, Rect):
            return
        if display.width <= 0 or display.height <= 0:
            return
        dx = round(float(pointer[0]) - (float(display.left) + float(fraction[0]) * display.width))
        dy = round(float(pointer[1]) - (float(display.top) + float(fraction[1]) * display.height))
        if dx == 0 and dy == 0:
            return
        move_by = getattr(window, "move_by", None)
        if callable(move_by):
            move_by(int(dx), int(dy))

    def _layout_rects(self, windows: list[object]) -> dict[object, Rect]:
        """Committed layout rect per window: what the user currently sees."""
        return {window: self._layout_reference_rect(window) for window in windows}

    @staticmethod
    def _layout_reference_rect(window: object) -> Rect:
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
    def _center_window(self, window: object, work_area: Rect | None = None) -> None:
        bounds = Rect(self.app.surface.get_rect()) if work_area is None else Rect(work_area)
        rect = self._full_window_rect(window)
        target = Rect(0, 0, rect.width, rect.height)
        target.center = bounds.center
        self._set_window_tiling_target(window, int(target.x), int(target.y))
        current = Rect(window.rect)
        window.move_by(target.x - current.x, target.y - current.y)

    def center_windows(self, windows: Iterable[object]) -> None:
        for window in windows:
            if window is None:
                continue
            self._center_window(window)

    # ------------------------------------------------------------------
    # Spatial row grouping (used to derive solve order from current layout)
    # ------------------------------------------------------------------
    def _spatial_rows(
        self,
        windows: list[object],
        rects: dict[object, Rect],
    ) -> list[list[object]]:
        """Rows of windows sharing a top edge, ordered top-to-bottom and left-to-right."""
        return spatial_rows(windows, rects, int(self.gap))

    def _solve(
        self,
        order: list[object],
        rects: dict[object, Rect],
        work: Rect,
        force_row_before: set[object] | None = None,
        *,
        focused_window: object | None = None,
        allow_focus_column: bool = True,
        min_zoom: float | None = None,
        balance_counts: bool = True,
    ) -> Layout:
        """Pack and position ``order``; the only entry point to the solver.

        When focus zoom is enabled and a main window is available, the solver
        keeps it at 100% and shrinks its peers just enough to fit; a peer set
        that cannot fit above ``min_zoom`` falls back to the uniform solve.
        Explicit drop layouts pass ``allow_focus_column=False`` so a forced edge
        row is not overridden by the main-plus-column candidate.
        """
        effective_min_zoom = self.min_zoom if min_zoom is None else float(min_zoom)
        focus = self.focused_window if focused_window is None else focused_window
        if self.focus_zoom_enabled and self.zoom_to_fit and focus is not None:
            focused_layout = solve_focus(
                order,
                rects,
                work,
                int(self.gap),
                focus,
                force_row_before,
                min_zoom=effective_min_zoom,
                allow_column=bool(allow_focus_column),
                balance_counts=balance_counts,
            )
            if focused_layout is not None:
                return focused_layout
        return solve(
            order,
            rects,
            work,
            int(self.gap),
            force_row_before,
            workspace_index=int(self.current_workspace),
            min_zoom=effective_min_zoom if self.zoom_to_fit else 1.0,
            membership=self._workspace_membership(order),
            balance_counts=balance_counts,
        )

    # ------------------------------------------------------------------
    # Z-order normalization (deeper pages render behind nearer pages)
    # ------------------------------------------------------------------
    def _reorder_container(self, container: list, desired: list[object]) -> None:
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

    def _apply_layer_z_order(
        self,
        page_layers: list[list[object]],
        demote: set[object] | None = None,
        promote: set[object] | None = None,
    ) -> None:
        """Record the solved page grouping and apply explicit z-order intent.

        The scene-graph order is the source of truth for stacking. It is only
        changed for windows the caller explicitly raises or lowers (and for
        windows that just became visible, which the caller passes as promoted).
        Deriving z-order from the page grouping would reshuffle a user's own
        stacking on every relayout: the pages are a packing artifact, and a drop
        or a row-preserving relayout re-derives the packing order, which is not
        the visual stacking order.
        """
        self._last_solve_layers = [list(page) for page in page_layers]

        demote = demote or set()
        promote = promote or set()

        desired: list[object] = [window for page in page_layers for window in page]
        if demote:
            desired = [w for w in desired if w in demote] + [w for w in desired if w not in demote]
        if promote:
            desired = [w for w in desired if w not in promote] + [w for w in desired if w in promote]

        self._last_solve_layers = [list(page) for page in page_layers]

        members = set(desired)
        for container in self._layout_containers(members):
            self._reorder_container(container, desired)

    def _layout_containers(self, members: set[object]) -> list[list]:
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
        placements: dict[object, tuple[int, int]],
        snapshot: _SceneSnapshot | None,
        *,
        immediate: bool,
        immediate_windows: Iterable[object] | None = None,
        skip_windows: set[object] | None = None,
        clamp: bool = False,
        zoom: float | None = None,
        zooms: dict[object, float] | None = None,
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
        target_zooms: dict[object, float] = {}
        scale_windows: list[object] = []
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
        stagger_slots: dict[object, int] = {}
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
            if zoom_changes:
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
        newly_visible: Iterable[object] | None = None,
        raised_windows: Iterable[object] | None = None,
        demoted_windows: Iterable[object] | None = None,
        *,
        include_hidden: bool = False,
        immediate: bool = False,
        immediate_windows: Iterable[object] | None = None,
        force: bool = False,
        preserve_existing_rows: bool = False,
        as_visibility_event: bool = False,
        focused_window: object | None = None,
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
        if (not self.enabled and not force) or not windows:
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

    def _workspace_membership(self, windows: list[object]) -> dict[object, int]:
        """Persisted workspace of each window (missing = never assigned)."""
        membership: dict[object, int] = {}
        for window in windows:
            workspace = getattr(window, "_window_workspace", None)
            if workspace is not None:
                membership[window] = int(workspace)
        return membership

    def _sync_workspace_hidden(self) -> None:
        """Suppress rendering of windows outside the current workspace.

        ``window.visible`` stays user intent; the tiler marks non-current
        workspaces with ``_workspace_hidden`` so the scene neither draws nor
        hit-tests them.
        """
        multi = int(self.last_workspace_count) > 1
        current = int(self.current_workspace)
        for window in self._scene_snapshot().windows:
            hidden = multi and self.workspace_of(window) != current
            if bool(getattr(window, "_workspace_hidden", False)) == hidden:
                continue
            window._workspace_hidden = hidden
            invalidate = getattr(window, "invalidate", None)
            if callable(invalidate):
                invalidate()

    def workspace_of(self, window: object) -> int:
        """Index of the window's workspace (persisted across solves)."""
        workspace = self._workspace_of.get(window)
        if workspace is None:
            workspace = getattr(window, "_window_workspace", 0)
        return int(workspace or 0)

    def set_workspace(self, index: int, *, immediate: bool = False) -> None:
        """Select the workspace to lay out (clamped to the available ones)."""
        self.current_workspace = max(0, min(int(index), max(0, self.last_workspace_count - 1)))
        if self.enabled:
            self.arrange_windows(force=True, immediate=immediate)
        else:
            self._sync_workspace_hidden()

    def reset_workspace(self) -> None:
        """Return to the first workspace (used when the window set changes)."""
        self.current_workspace = 0

    def _solved_rects(self, layout: Layout) -> dict[object, Rect]:
        """Absolute rect of every placement, sized from the window itself."""
        rects: dict[object, Rect] = {}
        for window, (x, y) in layout.placements.items():
            size = layout.sizes.get(window)
            if size is None:
                size = self._natural_size(window)
            rects[window] = Rect(int(x), int(y), int(size[0]), int(size[1]))
        return rects

    def _layout_has_illegal_overlap(self, layout: Layout, work: Rect) -> bool:
        rects = self._solved_rects(layout)
        return has_same_page_overlap(
            layout.page_layers, rects
        ) or has_illegal_cross_page_overlap(
            layout.page_layers, rects, work, huge_window_allowance=False
        )

    @staticmethod
    def _is_focus_layout(layout: Layout, focused_window: object) -> bool:
        """True when the layout keeps ``focused_window`` whole and scales peers."""
        zooms = layout.zooms
        if not zooms or focused_window not in zooms:
            return False
        if float(zooms[focused_window]) < 1.0 - 1e-9:
            return False
        return any(float(zoom) < 1.0 - 1e-9 for zoom in zooms.values())

    def arrange_windows_for_drop(
        self,
        window: object,
        drop_point: tuple[int, int] | None = None,
        *,
        include_hidden: bool = False,
        immediate: bool = False,
        force: bool = False,
        demoted_windows: Iterable[object] | None = None,
        promoted_windows: Iterable[object] | None = None,
        pin_first_row: bool = False,
    ) -> None:
        """Commit a drop using the row rules (edge opens a row, a band joins one).

        Without a drop point the window's own centre is used, which is the same reading the row
        rules apply when the pointer is not a usable aim.
        """
        if window is None or (not self.enabled and not force):
            return
        if drop_point is None:
            rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
            drop_point = (int(rect.centerx), int(rect.centery))
        self.row_drop(window, drop_point, immediate=bool(immediate))

    def _drop_rects(self, windows: list[object], dragged: object) -> dict[object, Rect]:
        """Reference rects for drop resolution.

        The dragged window reports where the user dropped it; every other window
        reports its committed position from before the drag started, so preview
        animations cannot move the resolved slot.
        """
        rects: dict[object, Rect] = {}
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

    def _is_acceptable(self, layout: Layout, dragged: object, work: Rect) -> bool:
        """True when a layout may be committed after a drop.

        Pages never overlap within themselves, and cross-page overlap is the
        overflow design, so the only defect is a collision inside one page.
        """
        rects = self._solved_rects(layout)
        return not has_same_page_overlap(layout.page_layers, rects)

    def _clean_candidate_orders(
        self, windows: list[object], dragged: object
    ) -> list[list[object]]:
        """Distinct deterministic packing orders to try as clean layouts.

        Every candidate keeps the *existing* relative order of the other windows
        and only moves the dragged window to a different slot, so a clean
        fallback can never re-layer a window the drop did not touch.
        """
        others = [window for window in windows if window is not dragged]
        orders: list[list[object]] = [list(windows)]
        orders.extend(
            others[:index] + [dragged] + others[index:] for index in range(len(others) + 1)
        )

        unique: list[list[object]] = []
        seen: set[tuple[int, ...]] = set()
        for order in orders:
            key = tuple(id(window) for window in order)
            if key in seen:
                continue
            seen.add(key)
            unique.append(order)
        return unique

    def row_state_for(self, windows: list[object]) -> list[list[object]]:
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
            rows = [list(windows)] if windows else []
        else:
            known = {member for row in rows for member in row}
            for window in windows:
                if window not in known:
                    rows[-1].append(window)
        self._row_rows = rows
        return rows

    def row_layout(
        self,
        windows: list[object],
        work: Rect,
        *,
        recency: dict[object, int] | None = None,
    ) -> tuple[dict[object, Rect], dict[object, float], list[object]]:
        """Rects, zooms and the windows evicted for want of room, from the row engine."""
        rows = self.row_state_for(list(windows))
        sizes = {member: self._natural_size(member) for member in windows}
        rects, zooms, surviving, evicted = layout_rows(
            rows,
            sizes,
            work,
            gap=int(self.gap),
            min_zoom=float(self.min_zoom),
            recency=recency,
        )
        self._row_rows = surviving
        return rects, zooms, evicted

    def commit_row_layout(
        self,
        windows: list[object],
        work: Rect,
        snapshot: object | None = None,
        *,
        immediate: bool = False,
        immediate_windows: Iterable[object] | None = None,
        recency: dict[object, int] | None = None,
    ) -> list[object]:
        """Lay the rows out and move the windows there, animating unless told otherwise.

        Only windows whose position or scale actually changes are moved: re-committing an identical
        layout would restart every tween, which made a no-op drop look like a re-layout.

        Returns the windows the engine drained; the caller owns whatever draining them means.
        """
        rects, zooms, evicted = self.row_layout(windows, work, recency=recency)
        placements: dict[object, tuple[int, int]] = {}
        changed_zooms: dict[object, float] = {}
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
        return list(evicted)

    def row_plan(
        self,
        window: object,
        drop_point: tuple[int, int],
        *,
        new_row: str | None = None,
        recency: dict[object, int] | None = None,
        commit: bool = False,
    ) -> tuple[dict[object, Rect], dict[object, float], list[object], Rect] | None:
        """Rows the drop would produce, plus their geometry.

        ``new_row`` is an explicit action rather than a gesture: ``"top"``/``"bottom"`` puts the
        window alone in a new row at that end whatever its own rect says; the snap action is that.

        The gesture itself is measured on the window's own body against the work area:

        * an edge touching a work-area edge opens a new row at that end;
        * anywhere else it joins the row whose band it is over, ordered by the drop's x.

        The menu bar and task bar are optional chrome and take no part in it. With ``commit`` the
        resulting structure is stored; otherwise the caller is only previewing.
        """
        snapshot = self._scene_snapshot()
        windows = self._ordered_windows(True, snapshot)
        if window not in set(windows):
            return None
        work = self._work_area_rect(snapshot)
        if work.width <= 0 or work.height <= 0:
            return None
        self.row_state_for(list(windows))
        bands = self.row_bands(list(windows), work)

        # Take the window out of its row first: a drop moves it between rows, never duplicates it.
        rows = [list(row) for row in (self._row_rows or []) if row]
        for row in rows:
            row[:] = [member for member in row if member is not window]
        rows = [row for row in rows if row]

        live = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        aim = (int(drop_point[0]), int(drop_point[1]))
        if not work.collidepoint(aim):
            aim = (int(live.centerx), int(live.centery))
        band = max(8, int(self.gap))
        if new_row == "top" or (new_row is None and live.top <= int(work.top) + band):
            rows = [[window]] + rows
        elif new_row == "bottom" or (
            new_row is None and live.bottom >= int(work.bottom) - band
        ):
            rows = rows + [[window]]
        else:
            chosen = min(
                bands,
                key=lambda entry: abs((entry[0] + entry[1]) // 2 - int(aim[1])),
                default=None,
            )
            index = None
            if chosen is not None:
                index = next(
                    (
                        position
                        for position, row in enumerate(rows)
                        if any(member is entry for entry in chosen[2] for member in row)
                    ),
                    None,
                )
            if index is None:
                rows = rows + [[window]]
            else:
                rects, zooms, _evicted = self.row_layout(list(windows), work)
                at = sum(
                    1
                    for member in rows[index]
                    if member in rects
                    and int(rects[member].left)
                    + round(float(rects[member].width) * float(zooms.get(member, 1.0))) / 2
                    <= int(aim[0])
                )
                rows[index].insert(at, window)

        sizes = {member: self._natural_size(member) for member in windows}
        rects, zooms, surviving, evicted = layout_rows(
            rows,
            sizes,
            work,
            gap=int(self.gap),
            min_zoom=float(self.min_zoom),
            recency=recency,
        )
        if commit:
            self._row_rows = surviving
        return rects, zooms, evicted, work

    def row_bands(
        self, windows: list[object], work: Rect
    ) -> list[tuple[int, int, list[object]]]:
        """Each row as ``(top, bottom, members)``, measured on the *drawn* boxes."""
        rects, zooms, _evicted = self.row_layout(list(windows), work)
        result: list[tuple[int, int, list[object]]] = []
        for row in self._row_rows or []:
            extents: list[tuple[int, int]] = []
            for member in row:
                rect = rects.get(member)
                if rect is None:
                    continue
                bottom = int(rect.top) + round(
                    float(rect.height) * float(zooms.get(member, 1.0))
                )
                extents.append((int(rect.top), bottom))
            if extents:
                result.append(
                    (
                        min(start for start, _end in extents),
                        max(end for _start, end in extents),
                        list(row),
                    )
                )
        return result

    def row_drop(
        self,
        window: object,
        drop_point: tuple[int, int],
        *,
        recency: dict[object, int] | None = None,
        immediate: bool = True,
        new_row: str | None = None,
    ) -> list[object]:
        """Place *window* by the row rules and commit the result.

        ``new_row`` is an explicit action rather than a gesture: ``"top"``/``"bottom"`` puts the
        window alone in a new row at that end whatever its own rect says. The snap action is exactly
        that, so it must not depend on the pointer having dragged the window to an edge.

        Two rules, measured on the window's own body against the work area:

        * an edge touching a work-area edge opens a new row at that end;
        * anywhere else it joins the row whose band it is over, ordered by the drop's x.

        The menu bar and task bar are optional chrome and take no part in this.
        """
        snapshot = self._scene_snapshot()
        windows = self._ordered_windows(True, snapshot)
        if window not in set(windows):
            return []
        work = self._work_area_rect(snapshot)
        if work.width <= 0 or work.height <= 0:
            return []
        self.row_state_for(list(windows))
        # The dropped window is the one the user is working with: it takes focus, and focus order is
        # what the per-row eviction uses to decide who gives way.
        self.focused_window = window
        record_focus = getattr(self, "_record_focus", None)
        if callable(record_focus):
            record_focus(window, list(windows))
        bands = self.row_bands(list(windows), work)

        # Take the window out of its row first: a drop moves it between rows, never duplicates it.
        rows = [list(row) for row in (self._row_rows or []) if row]
        for row in rows:
            row[:] = [member for member in row if member is not window]
        rows = [row for row in rows if row]

        live = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        # A pointer outside the work area (off-screen, or over the optional menu/task chrome) cannot
        # say which row the user meant — the window's own body decides instead.
        aim = (int(drop_point[0]), int(drop_point[1]))
        if not work.collidepoint(aim):
            aim = (int(live.centerx), int(live.centery))
        band = max(8, int(self.gap))
        if new_row == "top":
            rows = [[window]] + rows
        elif new_row == "bottom":
            rows = rows + [[window]]
        elif live.top <= int(work.top) + band:
            rows = [[window]] + rows
        elif live.bottom >= int(work.bottom) - band:
            rows = rows + [[window]]
        else:
            chosen = min(
                bands,
                key=lambda entry: abs((entry[0] + entry[1]) // 2 - int(aim[1])),
                default=None,
            )
            index = None
            if chosen is not None:
                index = next(
                    (
                        position
                        for position, row in enumerate(rows)
                        if any(member is entry for entry in chosen[2] for member in row)
                    ),
                    None,
                )
            if index is None:
                rows = rows + [[window]]
            else:
                rects, zooms, _evicted = self.row_layout(list(windows), work)
                at = sum(
                    1
                    for member in rows[index]
                    if member in rects
                    and int(rects[member].left)
                    + round(float(rects[member].width) * float(zooms.get(member, 1.0))) / 2
                    <= int(aim[0])
                )
                rows[index].insert(at, window)
        self._row_rows = rows
        evicted = self.commit_row_layout(
            list(windows), work, snapshot, immediate=immediate, recency=recency
        )
        if evicted and bool(getattr(self, "auto_drain_enabled", False)):
            # Per-row eviction only reports; draining is the caller's policy. Reuse the app's
            # existing drain path so a drained window leaves exactly as it does elsewhere.
            closer = getattr(self.app, "close_window_for_layout_drain", None)
            if callable(closer):
                for victim in evicted:
                    closer(victim)
                remaining = [member for member in windows if member not in set(evicted)]
                if len(remaining) > 1:
                    self.commit_row_layout(
                        remaining, work, self._scene_snapshot(), immediate=immediate
                    )
        return evicted

    def arrange_windows_during_drag(
        self,
        window: object,
        pointer_point: tuple[int, int],
        *,
        include_hidden: bool = False,
        show_scale: bool = True,
    ) -> None:
        """Live drag preview: move the peers to where the drop would put them.

        The dragged window keeps following the pointer, so only its *scale* is previewed. The
        preview uses the same row plan the drop will commit, so what you see is what lands.
        """
        if not self.enabled:
            return
        snapshot = self._scene_snapshot()
        windows = self._ordered_windows(bool(include_hidden), snapshot)
        if not windows or window not in set(windows):
            self.reset_drag_preview()
            return
        work = self._work_area_rect(snapshot)
        if work.width <= 0 or work.height <= 0:
            return
        self._ensure_drag_session(windows)
        plan = self.row_plan(window, pointer_point, commit=False)
        if plan is None:
            return
        rects, zooms, _evicted, _work = plan
        peers: dict[object, tuple[int, int]] = {}
        for member, rect in rects.items():
            if member is window:
                continue
            current = getattr(member, "rect", None)
            if isinstance(current, Rect) and (
                int(current.x), int(current.y)
            ) == (int(rect.x), int(rect.y)):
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
        if show_scale and self.zoom_to_fit and window in zooms:
            target_zoom = max(float(self.min_zoom), float(zooms[window]))
            if abs(float(getattr(window, "zoom", 1.0) or 1.0) - target_zoom) > 1e-3:
                self._animate_window_zoom_only(window, target_zoom, duration=0.12)
        self._drag_preview_window = window
        self._drag_preview_rects = {
            member: Rect(rect) for member, rect in rects.items() if member is not window
        }

    def _ensure_drag_session(self, windows: list[object]) -> None:
        """Capture each window's committed position once per drag session."""
        if self._drag_session_rects is not None and set(self._drag_session_rects) == set(windows):
            return
        rects: dict[object, Rect] = {}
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
        self._drag_session_layers = [list(page) for page in (self._last_solve_layers or [])]

    def reset_drag_preview(self) -> None:
        """Forget the drag session and any latched preview slot."""
        self._drag_preview_window = None
        self._drag_preview_plan = None
        self._drag_preview_rects = None
        self._drag_session_rects = None
        self._drag_session_zooms = None
        self._drag_session_layers = None

    # ------------------------------------------------------------------
    # Public: misc
    # ------------------------------------------------------------------
    def initialize_window_positions(self) -> None:
        if not self.enabled:
            return
        self.arrange_windows(immediate=True)

    def is_top_z_order_for_group(self, window: object) -> bool:
        """True when no later (in-front) window overlaps ``window``."""
        windows = self._visible_windows()
        if window not in windows:
            return False
        rect = self._full_window_rect(window)
        return not any(
            rect.colliderect(self._full_window_rect(other))
            for other in windows[windows.index(window) + 1:]
        )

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
