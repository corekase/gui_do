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

            if bool(node.is_window()):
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

    def _resolve_focus_window(
        self,
        windows: list[object],
        *,
        explicit: object | None = None,
        newly_shown: Iterable[object] | None = None,
        promoted: Iterable[object] | None = None,
    ) -> object | None:
        """Pick the main (100%-size) window for this solve.

        Precedence: an explicit request (a raise/drop names its window), then a
        window that just became visible, then a promoted (raised) window, then
        the previously focused window if it is still on screen, then the
        scene's active window, then the topmost window.
        """
        visible = [window for window in windows if getattr(window, "visible", False)]
        if not visible:
            return None
        pool = set(visible)
        if explicit is not None and explicit in pool:
            return explicit
        for collection in (newly_shown, promoted):
            if collection is None:
                continue
            picked = self._last_in_order(collection, visible)
            if picked is not None:
                return picked
        if self.focused_window in pool:
            return self.focused_window
        active_window = getattr(self._bound_scene(), "active_window", None)
        if callable(active_window):
            with contextlib.suppress(Exception):
                active = active_window()
                if active in pool:
                    return active
        return visible[-1]

    def _record_focus(self, window: object | None, windows: list[object]) -> None:
        """Track focus recency (oldest first) for automatic layout drain."""
        if window is None:
            return
        if not self._focus_history:
            self._focus_history = [
                candidate
                for candidate in windows
                if candidate is not window and getattr(candidate, "visible", False)
            ]
        else:
            known = {id(candidate) for candidate in self._focus_history}
            for candidate in windows:
                if (
                    candidate is not window
                    and getattr(candidate, "visible", False)
                    and id(candidate) not in known
                ):
                    self._focus_history.append(candidate)
                    known.add(id(candidate))
        self._focus_history = [
            candidate for candidate in self._focus_history if candidate is not window
        ]
        self._focus_history.append(window)

    def _prune_focus_history(self, windows: list[object]) -> None:
        visible = set(windows)
        self._focus_history = [
            candidate for candidate in self._focus_history if candidate in visible
        ]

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

    def _drain_for_overflow(
        self, windows: list[object], work: Rect, *, allow_column: bool = True
    ) -> list[object]:
        """Close oldest focused task-bar windows until the focused layout fits.

        Non-menu/non-task-bar windows return False from the app closer and are
        skipped. Closing suppresses the normal visibility re-tile: the current
        solve continues with the reduced set and animates everything else.
        """
        if (
            not self.auto_drain_enabled
            or not self.focus_zoom_enabled
            or not self.zoom_to_fit
        ):
            return []
        focus = self.focused_window
        closer = getattr(self.app, "close_window_for_layout_drain", None)
        if focus is None or len(windows) < 2 or not callable(closer):
            return []
        if self._focus_layout_fits(windows, work, allow_column=allow_column):
            return []

        candidates = self._drain_candidates(windows, focus)
        closed: list[object] = []
        while candidates and not self._focus_layout_fits(
            windows, work, allow_column=allow_column
        ):
            victim = candidates.pop(0)
            if not self._close_drain_victim(victim):
                continue
            closed.append(victim)
            windows[:] = [window for window in windows if window is not victim]
        return closed

    def _drop_zoom_floor(self) -> float:
        """Lowest peer scale an edge drop may use before draining windows."""
        return min(float(self.min_zoom), float(self.drop_min_zoom))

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

    def _drain_for_drop(
        self,
        window: object,
        windows: list[object],
        point: tuple[int, int],
        work: Rect,
        z_rank: dict[object, int] | None,
        *,
        min_zoom: float | None = None,
        pin_first_row: bool = False,
    ) -> list[object]:
        """Drain for an explicit drop using the drop's own forced-row layout.

        A top/bottom edge drop forces a row before/after the dragged window; the
        normal focus-fit probe would accept a compact column and stop draining
        too early, leaving the actual drop solve to fall back to a shrunken grid.
        The drop first tries its lower peer-zoom floor; only if that still cannot
        fit are oldest-focused windows drained.
        """
        if (
            not self.auto_drain_enabled
            or not self.focus_zoom_enabled
            or not self.zoom_to_fit
            or len(windows) < 2
        ):
            return []
        closer = getattr(self.app, "close_window_for_layout_drain", None)
        if not callable(closer):
            return []

        fit_zoom = self.min_zoom if min_zoom is None else float(min_zoom)

        def drop_fits() -> bool:
            return self._drop_layout_fits(
                window,
                windows,
                point,
                work,
                z_rank,
                min_zoom=fit_zoom,
                pin_first_row=pin_first_row,
            )

        candidates = self._drain_candidates(windows, window)
        closed: list[object] = []
        while candidates and not drop_fits():
            victim = candidates.pop(0)
            if not self._close_drain_victim(victim):
                continue
            closed.append(victim)
            windows[:] = [candidate for candidate in windows if candidate is not victim]
        return closed

    # ------------------------------------------------------------------
    # Work area
    # ------------------------------------------------------------------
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
    @staticmethod
    def _is_mid_animation(window: object) -> bool:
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

        def _apply_position(t: float) -> None:
            next_x = round(start_rect.x + ((int(target_x) - start_rect.x) * float(t)))
            next_y = round(start_rect.y + ((int(target_y) - start_rect.y) * float(t)))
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

    def _row_preserving_plan(
        self,
        windows: list[object],
        newly_shown: set[object],
    ) -> tuple[list[object], set[object]]:
        """Keep already-tiled windows on their current rows across relayouts.

        Windows that were previously tiled (they carry a stable
        ``_window_tiling_target_rect``) are grouped into their current spatial
        rows, and a row break is forced at the head of every row after the
        first. This gives windows a *preference to stay on their row* when a
        peer is hidden or shown, instead of collapsing onto a single row.

        Newly shown windows -- and any window without a prior tiling target --
        are treated as free: they are appended after the preserved windows with
        no forced break, so they flow into an existing row when they fit or
        start a new one otherwise. When fewer than two established rows exist
        there is nothing to preserve, so the caller's order is returned
        unchanged for a clean pack.
        """
        established = [
            window
            for window in windows
            if isinstance(getattr(window, "_window_tiling_target_rect", None), Rect)
            and window not in newly_shown
        ]
        if len(established) < 2:
            return list(windows), set()

        established_set = set(established)
        # Preserve rows *within their page*: page order is the previous layering,
        # and rows are derived per page. Grouping all windows by y across pages
        # would pull a backdrop page's window into the front page's ordering.
        rows: list[list[object]] = []
        for page in self._last_solve_layers or []:
            members = [window for window in page if window in established_set]
            if not members:
                continue
            ref_rects = {window: self._layout_reference_rect(window) for window in members}
            rows.extend(self._spatial_rows(members, ref_rects))
        placed = {window for row in rows for window in row}
        remaining = [window for window in established if window not in placed]
        if remaining:
            ref_rects = {window: self._layout_reference_rect(window) for window in remaining}
            rows.extend(self._spatial_rows(remaining, ref_rects))
        if len(rows) < 2:
            return list(windows), set()

        force_row_before = {row[0] for row in rows[1:] if row}
        preserved_order = [window for row in rows for window in row]
        free_windows = [window for window in windows if window not in established_set]
        return preserved_order + free_windows, force_row_before

    # ------------------------------------------------------------------
    # Shelf packing (delegates to the pure solver)
    # ------------------------------------------------------------------
    def _pack_pages(
        self,
        order: list[object],
        rects: dict[object, Rect],
        work: Rect,
        force_row_before: set[object] | None = None,
        *,
        balance_counts: bool = True,
    ) -> tuple[list[Page], set[object]]:
        """Pack into pages of shelves; returns the pages and the too-wide set."""
        return pack_pages(
            order,
            rects,
            work,
            int(self.gap),
            force_row_before,
            balance_counts=balance_counts,
        )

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

    def _place_single_window(
        self,
        window: object,
        work: Rect,
        snapshot: _SceneSnapshot | None,
        immediate: bool,
        immediate_windows: Iterable[object] | None = None,
    ) -> None:
        """Center the lone window at 100% (it is by definition the focused one)."""
        self.focused_window = window
        width, height = self._natural_size(window)
        target = Rect(0, 0, int(width), int(height))
        target.center = work.center
        self._apply_placements(
            {window: (int(target.x), int(target.y))},
            snapshot,
            immediate=immediate,
            immediate_windows=immediate_windows,
            zoom=1.0 if self.zoom_to_fit else None,
        )

    # ------------------------------------------------------------------
    # Public: primary tiling
    # ------------------------------------------------------------------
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
        """Tile the scene's (visible) windows into a centered, non-overlapping packing."""
        snapshot = self._scene_snapshot()
        windows = self._ordered_windows(bool(include_hidden), snapshot)
        if (not self.enabled and not force) or not windows:
            return
        work = self._work_area_rect(snapshot)
        if work.width <= 0 or work.height <= 0:
            return
        if len(windows) == 1:
            self._place_single_window(windows[0], work, snapshot, immediate, immediate_windows)
            self._recently_shown = {windows[0]}
            return

        promoted = set(self._select(raised_windows, windows))
        demoted = set(self._select(demoted_windows, windows))
        newly_shown = set(self._select(newly_visible, windows))

        # A pin only holds while its window is still part of the visible set.
        pinned_main = getattr(self, "pinned_first_row_window", None)
        if pinned_main is not None and not (
            pinned_main in windows and bool(getattr(pinned_main, "visible", False))
        ):
            self.pinned_first_row_window = None
            promoted.discard(pinned_main)
            pinned_main = None

        # A forced visibility relayout may not name the windows that became
        # visible, so always fold in the visibility delta: a window that opened
        # since the previous solve must take part, or it would be mistaken for a
        # pre-existing mid-animation window and never placed.
        visible_now = {window for window in windows if bool(getattr(window, "visible", False))}
        had_visible_before = bool(self._last_visible_windows)
        if preserve_existing_rows:
            newly_shown |= visible_now - self._last_visible_windows
        self._last_visible_windows = visible_now

        # Every relayout targets the whole set, including windows that are still
        # animating open. Keeping a stale mid-open target makes the final layout
        # inconsistent when a second window opens before the first settles; the
        # in-flight window is redirected to its slot in the new solution instead
        # (its visibility transition is unaffected -- only the tile tween
        # restarts from the current position).
        skipped: set[object] = set()

        # A window that becomes visible joins the workspace the user is looking at.
        # Following the window's old workspace instead switched away from every
        # other window and suppressed them all.
        explicit_shown = list(newly_visible or ())
        for newly in (explicit_shown or list(newly_shown)):
            try:
                newly._window_workspace = int(self.current_workspace)
            except Exception:
                pass

        # The main window: an explicit raise/drop names it, a window that just
        # opened takes focus, otherwise the current focus persists.
        previous_focus = self.focused_window
        resolved_focus = self._resolve_focus_window(
            windows,
            explicit=focused_window,
            newly_shown=explicit_shown or newly_shown,
            promoted=promoted,
        )
        if resolved_focus is not None and (
            resolved_focus is not previous_focus
            or resolved_focus not in self._focus_history
        ):
            self._record_focus(resolved_focus, windows)
        self.focused_window = resolved_focus

        # Automatic drain: a focused layout that cannot fit closes the oldest
        # focused task-bar windows until it can. Non-menu windows are refused by
        # the app closer and are skipped.
        drained = self._drain_for_overflow(windows, work)
        if drained:
            removed = set(drained)
            visible_now -= removed
            self._last_visible_windows = visible_now
            newly_shown -= removed
            promoted -= removed
            demoted -= removed
            self._recently_shown -= removed
            self._prune_focus_history(windows)

        rects = self._placement_rects(windows, skipped)

        # The canonical packing is registration order with no forced rows: it
        # consumes sizes only, so repeating it reproduces the same layout
        # (idempotent). Row preservation is opt-in for visibility events, where
        # windows keep their current row as a peer appears or disappears.
        #
        # A window whose row was established only because it just became visible
        # is kept free for the next visibility reflow too: when several task bar
        # buttons are pressed quickly, that transient row must not pin the
        # window after the set changes again (e.g. the old main is hidden), or it
        # stays at a stale slot until a manual drag re-tiles it.
        if preserve_existing_rows:
            if pinned_main is not None:
                # An explicit pin outranks row preservation.
                order, forced = self._pin_plan(pinned_main, windows)
            else:
                free_windows = set(newly_shown)
                free_windows.update(
                    window for window in self._recently_shown if window in set(windows)
                )
                order, forced = self._row_preserving_plan(windows, free_windows)
            preferred = self._solve(order, rects, work, forced)
            clean = self._solve(windows, rects, work)
            layout = self._prefer_clean(
                preferred, clean, work, focused_window=self.focused_window
            )
            if pinned_main is not None:
                layout = self._prefer_pinned(preferred, clean, layout, work)
        else:
            if pinned_main is not None:
                order, forced = self._pin_plan(pinned_main, windows)
                preferred = self._solve(order, rects, work, forced)
                clean = self._solve(windows, rects, work)
                layout = self._prefer_pinned(
                    preferred,
                    clean,
                    self._prefer_clean(
                        preferred, clean, work, focused_window=self.focused_window
                    ),
                    work,
                )
            else:
                # Registration order with no forced rows *is* the clean layout, so
                # there is nothing to compare against: one solve.
                layout = self._solve(windows, rects, work)

        self.last_overflow = int(layout.overflow)
        self.last_zoom = float(layout.zoom)
        self.last_workspace_count = int(layout.workspace_count)
        self._workspace_of = dict(layout.workspace_of)
        for placed, workspace in layout.workspace_of.items():
            placed._window_workspace = int(workspace)
        self.current_workspace = min(
            int(self.current_workspace), max(0, int(self.last_workspace_count) - 1)
        )
        self._sync_workspace_hidden()
        self._apply_layer_z_order(layout.page_layers, demote=demoted, promote=promoted | newly_shown)
        self._apply_placements(
            layout.placements,
            snapshot,
            immediate=bool(immediate),
            immediate_windows=immediate_windows,
            skip_windows=skipped,
            zooms=layout.zooms if self.zoom_to_fit else None,
            duration=(
                WINDOW_TILING_VISIBILITY_ANIMATION_DURATION_SECONDS
                if as_visibility_event
                else None
            ),
        )
        # A shown window's row stays transient until that window is hidden.
        # Visibility solves accumulate it and canonical solves (tile/drop) must
        # not settle it, or a later set change can pin it to a stale slot.
        visible_set = set(windows)
        if preserve_existing_rows and had_visible_before:
            self._recently_shown = {
                window
                for window in (set(newly_shown) | self._recently_shown)
                if window in visible_set
            }
        else:
            # A canonical solve does not settle a row that was established by a
            # recent show; only hidden windows leave the transient set.
            self._recently_shown = {
                window for window in self._recently_shown if window in visible_set
            }
        self._prune_focus_history(windows)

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

    def _placement_rects(
        self, windows: list[object], skipped: set[object]
    ) -> dict[object, Rect]:
        """Packing reference rect per window.

        Only the size is consumed by the solver, so the rect is a carrier: a
        skipped (mid-animation) window reports its committed target so peers are
        packed around where it is going, everything else reports its live rect.
        """
        rects: dict[object, Rect] = {}
        for window in windows:
            rect = self._natural_rect(window)
            if window in skipped:
                stable = getattr(window, "_window_tiling_target_rect", None)
                if isinstance(stable, Rect):
                    rect = Rect(stable.x, stable.y, rect.width, rect.height)
            rects[window] = rect
        return rects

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

    def _prefer_clean(
        self,
        preferred: Layout,
        clean: Layout,
        work: Rect,
        focused_window: object | None = None,
    ) -> Layout:
        """Prefer the canonical re-tile only when the preferred layout is worse.

        The clean layout wins only when it is overlap-free and needs no more
        pages while the preferred layout overlaps. Between two valid focus
        layouts, the row count closest to a square-ish grid wins; when the row
        counts tie, the one that leaves the peers larger wins.
        """
        if len(clean.pages) > len(preferred.pages):
            return preferred
        if self._layout_has_illegal_overlap(clean, work):
            return preferred
        if self._layout_has_illegal_overlap(preferred, work):
            return clean
        total = len(clean.placements)
        if total > 1:
            desired_rows = isqrt(total - 1) + 1
            preferred_rows = sum(len(page) for page in preferred.pages)
            clean_rows = sum(len(page) for page in clean.pages)
            preferred_distance = abs(preferred_rows - desired_rows)
            clean_distance = abs(clean_rows - desired_rows)
            if clean_distance < preferred_distance:
                return clean
            if preferred_distance < clean_distance:
                return preferred
        if focused_window is not None and self._is_focus_layout(
            preferred, focused_window
        ) and self._is_focus_layout(clean, focused_window):
            if float(clean.zoom) > float(preferred.zoom) + 1e-9:
                return clean
        return preferred

    @staticmethod
    def _pin_plan(pinned_window, windows) -> tuple[list[object], set[object]]:
        """Order/forced-row plan that keeps ``pinned_window`` alone in the first row."""
        order = [pinned_window] + [window for window in windows if window is not pinned_window]
        forced: set[object] = {pinned_window}
        if len(order) > 1:
            forced.add(order[1])
        return order, forced

    def _prefer_pinned(self, preferred: Layout, clean: Layout, chosen: Layout, work: Rect) -> Layout:
        """Keep an explicit top-snap layout unless it costs a page or overlaps.

        Ordinary re-tiles prefer the canonical packing; a pin is a user action, so it only
        yields to the clean solve when that solve is genuinely safer.
        """
        if chosen is not clean:
            return chosen
        if len(preferred.pages) > len(clean.pages):
            return chosen
        if self._layout_has_illegal_overlap(preferred, work):
            return chosen
        return preferred

    @staticmethod
    def _is_focus_layout(layout: Layout, focused_window: object) -> bool:
        """True when the layout keeps ``focused_window`` whole and scales peers."""
        zooms = layout.zooms
        if not zooms or focused_window not in zooms:
            return False
        if float(zooms[focused_window]) < 1.0 - 1e-9:
            return False
        return any(float(zoom) < 1.0 - 1e-9 for zoom in zooms.values())

    @staticmethod
    def _select(candidates: Iterable[object] | None, windows: list[object]) -> list[object]:
        """Keep layout members that are visible, de-duplicated, in input order."""
        if candidates is None:
            return []
        members = set(windows)
        result: list[object] = []
        seen: set[object] = set()
        for candidate in candidates:
            if candidate in seen or candidate not in members:
                continue
            if not bool(getattr(candidate, "visible", False)):
                continue
            result.append(candidate)
            seen.add(candidate)
        return result

    # ------------------------------------------------------------------
    # Drop / drag insertion
    # ------------------------------------------------------------------
    def _insertion_plan_for_drop(
        self,
        moving_window: object,
        drop_point: tuple[int, int],
        other_windows: list[object],
        layout_rects: dict[object, Rect],
        z_rank: dict[object, int] | None = None,
        *,
        work: Rect | None = None,
        pin_first_row: bool = False,
    ) -> tuple[list[object], set[object]]:
        """Build a packing plan that inserts ``moving_window`` at the drop slot.

        Returns ``(order, force_row_before)``:

        * ``order`` is the registration-style packing order with the moving
          window spliced in at the resolved position;
        * ``force_row_before`` is the set of windows that must start a new row,
          used to materialise a *new* row above / below / between existing rows
          when the drop lands in the empty space rather than on an existing row.

        The drop is resolved against the current spatial rows of the other
        windows. When several rows overlap the drop vertically (e.g. a large
        backdrop window whose band envelops a smaller foreground row) the
        *frontmost* row -- the one with the highest z-order, i.e. what the user
        actually sees on top -- wins, so a window can be dropped between two
        foreground windows even while a larger window sits behind them. This is
        independent of the specific windows present and scales with their count.
        """
        drop_x = int(drop_point[0])
        drop_y = int(drop_point[1])
        z_rank = z_rank or {}

        rows = self._spatial_rows(other_windows, layout_rects)
        if not rows:
            return [moving_window], set()

        reading_order = [w for row in rows for w in row]

        if pin_first_row:
            # Explicit top action: the moving window starts the first row alone
            # (when a solution exists) and the next window is forced to break
            # after it, so the remaining windows keep their relative order.
            order = [moving_window] + [
                window for window in other_windows if window is not moving_window
            ]
            force: set[object] = {moving_window}
            if len(order) > 1:
                force.add(order[1])
            return order, force

        # Per-row geometry plus the reading-order index where the row begins.
        bands: list[RowBand] = []
        start_index = 0
        for row in rows:
            tops = [int(layout_rects[window].top) for window in row]
            bottoms = [int(layout_rects[window].bottom) for window in row]
            bands.append(
                RowBand(
                    row=row,
                    top=int(min(tops)),
                    bottom=int(max(bottoms)),
                    z_rank=max((int(z_rank.get(window, 0)) for window in row), default=0),
                    start_index=int(start_index),
                )
            )
            start_index += len(row)

        # Rows whose vertical band contains the drop point.
        containing = [band for band in bands if band.top <= drop_y <= band.bottom]
        edge_band = max(8, int(self.gap))
        top_edge = bool(work is not None and drop_y <= int(work.top) + edge_band)
        bottom_edge = bool(
            work is not None and drop_y >= int(work.bottom) - edge_band
        )
        force: set[object] = set()
        if top_edge:
            # A drop at the top edge starts a new top row, even if the pointer is
            # a few pixels inside the current top row's band. Force the old top
            # row to break so the dragged window is not spliced in at its left.
            index = 0
            force.add(moving_window)
            if reading_order:
                force.add(reading_order[0])
        elif bottom_edge:
            # Symmetric bottom edge: append a new bottom row, isolated from the
            # current bottom row.
            index = len(reading_order)
            force.add(moving_window)
        elif containing:
            # Prefer a row whose horizontal span actually covers the drop point
            # (dropping left of a centred row lands on the window behind it, not
            # inside the row), then the frontmost of those rows.
            spanning = [
                band
                for band in containing
                if min(int(layout_rects[w].left) for w in band.row)
                <= drop_x
                <= max(int(layout_rects[w].right) for w in band.row)
            ]
            target = max(spanning or containing, key=lambda band: band.z_rank)
            index = target.start_index
            for window in target.row:
                if drop_x <= int(layout_rects[window].centerx):
                    break
                index += 1
            # Inserting at the row's left edge means "left of this row": the
            # dragged window starts the row and the row's windows follow it in
            # the same shelf. Landing inside the row just joins it.
            if index == target.start_index:
                force.add(moving_window)
        else:
            # The drop is in empty vertical space -> create a NEW row above,
            # below, or between existing rows. Find the row position by
            # comparing the drop against each row's vertical center line.
            insert_row_pos = 0
            for band in bands:
                center = (band.top + band.bottom) / 2.0
                if drop_y > center:
                    insert_row_pos += 1
                else:
                    break

            if insert_row_pos <= 0:
                index = 0
            elif insert_row_pos >= len(bands):
                index = len(reading_order)
            else:
                index = bands[insert_row_pos].start_index

            force.add(moving_window)
            # Force the following window (head of the next row) to break too, so
            # the new row stays isolated instead of absorbing the moving window.
            if index < len(reading_order):
                force.add(reading_order[index])

        # Splice the moving window into the *existing* order of the other
        # windows, immediately before the anchor slot. The others keep their
        # relative order, so a drop never re-layers windows it did not touch
        # (a lowered window stays behind), while the moving window still lands
        # in the row/slot the drop resolved to (row members are contiguous in
        # the order, because the order is the flattened row layout).
        anchor = reading_order[index] if index < len(reading_order) else None
        z_order: list[object] = []
        for window in other_windows:
            if window is anchor:
                z_order.append(moving_window)
            z_order.append(window)
        if moving_window not in z_order:
            z_order.append(moving_window)
        return z_order, force

    def _drop_z_rank(self, scene_snapshot: _SceneSnapshot | None) -> dict[object, int]:
        """Map each scene window to its z-order rank (higher = drawn in front)."""
        if scene_snapshot is None:
            scene_snapshot = self._scene_snapshot()
        return dict(scene_snapshot.z_rank)

    def _resolve_drop_point(
        self,
        window: object,
        drop_point: tuple[int, int],
        work: Rect,
    ) -> tuple[int, int]:
        """Map a drop point to a reference inside the padded work area.

        The pointer can be: inside the work area; in the screen border padding
        or over menu/task-bar chrome (on screen but outside the work area); or
        genuinely off the screen. Everything on screen resolves by snapping to
        the nearest work-area edge (so an edge drop -- top/bottom menu/task bar
        or side padding -- lands on that edge slot). Only a pointer genuinely
        off the screen falls back to the window's own position clamped into the
        work area. Returns a point guaranteed to lie within ``work``.
        """
        # The draggable area (bounded_area_rect) excludes menu/task-bar chrome,
        # but the pointer can still be over that chrome -- it is on screen. Use
        # the full screen as the "on screen" boundary so menu/task-bar regions
        # are clamped to the work edge (like side padding) instead of being
        # misclassified as off-screen and resolved from the window center.
        outer = Rect(self.app.surface.get_rect())
        drop_x, drop_y = int(drop_point[0]), int(drop_point[1])
        if work.left <= drop_x <= work.right and work.top <= drop_y <= work.bottom:
            return drop_point
        if outer.left <= drop_x <= outer.right and outer.top <= drop_y <= outer.bottom:
            # On screen but outside the padded work area: side 16px padding and
            # the menu bar (top) / task bar (bottom) chrome. Snap to the work
            # edge so an edge drop resolves to that edge slot.
            return (
                min(max(drop_x, work.left), work.right),
                min(max(drop_y, work.top), work.bottom),
            )
        # Genuinely off-screen: the window was dragged to the screen edge, so
        # resolve from its actual position clamped into the work area.
        win_rect = self._full_window_rect(window)
        return (
            min(max(int(win_rect.centerx), work.left), work.right),
            min(max(int(win_rect.centery), work.top), work.bottom),
        )

    def _drop_at_edge(self, work: Rect, point: tuple[int, int]) -> bool:
        """True when a drop point lies in the work area's edge band."""
        band = max(8, int(self.gap))
        x, y = int(point[0]), int(point[1])
        return (
            x <= int(work.left) + band
            or x >= int(work.right) - band
            or y <= int(work.top) + band
            or y >= int(work.bottom) - band
        )

    def arrange_windows_for_drop(
        self,
        window: object,
        drop_point: tuple[int, int],
        *,
        include_hidden: bool = False,
        immediate: bool = False,
        force: bool = False,
        demoted_windows: Iterable[object] | None = None,
        promoted_windows: Iterable[object] | None = None,
        pin_first_row: bool = False,
    ) -> None:
        snapshot = self._scene_snapshot()
        windows = self._ordered_windows(bool(include_hidden), snapshot)
        if (not self.enabled and not force) or not windows:
            return
        if window not in set(windows):
            self.arrange_windows(include_hidden=include_hidden, immediate=immediate, force=force)
            return
        work = self._work_area_rect(snapshot)
        if work.width <= 0 or work.height <= 0:
            return
        if len(windows) == 1:
            self._place_single_window(windows[0], work, snapshot, immediate)
            return

        # The dragged window is the one the user is working with: it becomes
        # the focused (full size) window for this solve, and it is the newest
        # focus for drain recency.
        self.focused_window = window
        self._record_focus(window, windows)

        rects = self._drop_rects(windows, window)
        others = [other for other in windows if other is not window]
        point = self._resolve_drop_point(window, drop_point, work)

        demoted = set(self._select(demoted_windows, windows))
        promoted = set(self._select(promoted_windows, windows))
        if pin_first_row and window is not None and bool(getattr(window, "visible", False)):
            # Sticky: every later solve keeps this window in the first row, so closing a
            # peer (or any other relayout) cannot push the user's main window down.
            self.pinned_first_row_window = window

        # A drop on the window's own slot is a no-op: restore the committed
        # layout captured at drag start instead of re-inserting the window into
        # a peer row (a tiny drag must not re-tile the scene). Explicit top
        # actions bypass this so a scaled window already at the top-centre still
        # gets promoted and re-solved.
        if (
            not pin_first_row
            and self._drag_session_rects is not None
            and self._drop_on_own_slot(window, drop_point)
        ):
            self._restore_drag_session(window, snapshot, immediate, demote=demoted, promote=promoted)
            return

        # Drops solve through the same focus/drain lifecycle as ordinary
        # relayouts. Only edge drops drain: an interior drop that merely reorders
        # a full-size main over scaled peers must not close them because the
        # forced-row arrangement happens to be infeasible.
        edge_drop = self._drop_at_edge(work, point)
        drop_min_zoom = float(self.min_zoom)
        drained: list[object] = []
        if edge_drop and self.zoom_to_fit and self.focus_zoom_enabled:
            # Prefer shrinking the peers to the edge-drop floor over closing
            # windows. The normal tiling minimum is too conservative for a
            # forced top/bottom row; only drain when even the floor cannot fit.
            if not self._drop_layout_fits(
                window, windows, point, work, snapshot.z_rank,
                min_zoom=float(self.min_zoom),
                pin_first_row=pin_first_row,
            ):
                floor = self._drop_zoom_floor()
                if self._drop_layout_fits(
                    window, windows, point, work, snapshot.z_rank,
                    min_zoom=floor,
                    pin_first_row=pin_first_row,
                ):
                    drop_min_zoom = floor
                else:
                    drop_min_zoom = floor
                    drained = self._drain_for_drop(
                        window, windows, point, work, snapshot.z_rank,
                        min_zoom=floor,
                        pin_first_row=pin_first_row,
                    )
        if drained:
            removed = set(drained)
            demoted -= removed
            promoted -= removed
            self._recently_shown -= removed
            self._prune_focus_history(windows)
            rects = self._drop_rects(windows, window)
            others = [other for other in windows if other is not window]

        order, forced = self._insertion_plan_for_drop(
            window,
            point,
            others,
            rects,
            snapshot.z_rank,
            work=work,
            pin_first_row=pin_first_row,
        )
        # A pinned (lowered) window owns page 0. A drop that starts a new row
        # after it must start a new page, or it would land on a lower shelf of
        # the pinned page and cover a peer.
        layout = self._solve(
            order,
            rects,
            work,
            forced,
            allow_focus_column=False,
            min_zoom=drop_min_zoom,
            balance_counts=False,
        )
        if not self._is_acceptable(layout, window, work):
            clean = self._first_acceptable_clean(
                windows, window, rects, work, allow_focus_column=False,
                min_zoom=drop_min_zoom,
                balance_counts=False,
            )
            if clean is not None:
                layout = clean

        if not edge_drop and not self._is_focus_layout(layout, window):
            # The forced row/edge packing could not keep the main window whole.
            # Prefer the standard focused solution (which may use the column)
            # over dropping to a uniform shrink or pagination.
            standard = self._solve(
                windows,
                rects,
                work,
                min_zoom=drop_min_zoom,
                balance_counts=False,
            )
            if self._is_focus_layout(standard, window) and self._is_acceptable(
                standard, window, work
            ):
                layout = standard

        self.last_overflow = int(layout.overflow)
        self.last_zoom = float(layout.zoom)
        self.last_workspace_count = int(layout.workspace_count)
        self._workspace_of = dict(layout.workspace_of)
        for placed, workspace in layout.workspace_of.items():
            placed._window_workspace = int(workspace)
        self.current_workspace = min(
            int(self.current_workspace), max(0, int(self.last_workspace_count) - 1)
        )
        self._sync_workspace_hidden()
        self._apply_layer_z_order(layout.page_layers, demote=demoted, promote=promoted)
        if self._placements_are_current(
            layout.placements, layout.zooms if self.zoom_to_fit else None
        ):
            # Dropping a window where it already is changes nothing: refresh the
            # committed targets but do not restart tweens (idempotence).
            for placed in layout.placements:
                rect = getattr(placed, "rect", None)
                if rect is not None:
                    self._set_window_tiling_target(placed, int(rect.x), int(rect.y))
        else:
            self._apply_placements(
                layout.placements,
                snapshot,
                immediate=bool(immediate),
                zooms=layout.zooms if self.zoom_to_fit else None,
            )
        self.reset_drag_preview()
        # A drop solves the moved window canonically, but its row (and other
        # recently shown rows) stays transient: a later visibility change must
        # re-tile instead of pinning it. Drops use the same lifecycle as normal
        # relayouts, which is the common edge-drop path.
        self._recently_shown.add(window)
        self._recently_shown &= set(windows)
        self._last_visible_windows = {
            window for window in windows if getattr(window, "visible", False)
        }
        self._prune_focus_history(windows)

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

    def _first_acceptable_clean(
        self,
        windows: list[object],
        dragged: object,
        rects: dict[object, Rect],
        work: Rect,
        *,
        allow_focus_column: bool = True,
        min_zoom: float | None = None,
        balance_counts: bool = True,
    ) -> Layout | None:
        """First canonical packing that accepts the dragged window, if any."""
        for order in self._clean_candidate_orders(windows, dragged):
            layout = self._solve(
                order,
                rects,
                work,
                allow_focus_column=allow_focus_column,
                min_zoom=min_zoom,
                balance_counts=balance_counts,
            )
            if self._is_acceptable(layout, dragged, work):
                return layout
        return None

    def arrange_windows_during_drag(
        self,
        window: object,
        pointer_point: tuple[int, int],
        *,
        include_hidden: bool = False,
    ) -> None:
        """Live drag preview: reflow the non-dragged windows to reveal the slot.

        The dragged window stays under the cursor (it is skipped on apply). The
        committed slot is *latched*: while the pointer stays in the same slot
        zone no tween is restarted, so the preview does not stutter. The zone is
        hit-tested against the stable target rects the peers are animating
        toward, never their live mid-animation rects.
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
        if len(windows) == 1:
            return

        self._ensure_drag_session(windows)
        if self._drop_on_own_slot(window, pointer_point):
            # Still inside the window's own committed slot: nothing to reveal.
            # If a slot was latched earlier, undo the preview so the scene
            # returns to its committed layout.
            if self._drag_preview_plan is not None:
                self._clear_drag_preview(window, snapshot)
            return

        others = [other for other in windows if other is not window]
        latched = (
            self._drag_preview_window is window
            and self._drag_preview_rects is not None
            and set(self._drag_preview_rects) == set(others)
        )
        # Resolve the drop insertion against the layout committed at drag start,
        # not the reflowed preview. Re-deriving rows from moving preview rects
        # can reorder unaffected windows as they animate; the session snapshot
        # preserves their spatial reading order for the whole gesture.
        reference = self._session_rects(windows, window)
        order, forced = self._insertion_plan_for_drop(
            window, pointer_point, others, reference, snapshot.z_rank, work=work
        )
        plan = (tuple(order), frozenset(forced))
        if latched and plan == self._drag_preview_plan:
            return

        rects = {item: self._natural_rect(item) for item in windows}
        layout = self._solve(
            order,
            rects,
            work,
            forced,
            allow_focus_column=False,
            balance_counts=False,
        )
        self._apply_placements(
            layout.placements,
            snapshot,
            immediate=False,
            skip_windows={window},
            zooms=layout.zooms if self.zoom_to_fit else None,
        )
        self._drag_preview_window = window
        self._drag_preview_plan = plan
        self._drag_preview_rects = {
            item: rect for item, rect in self._solved_rects(layout).items() if item is not window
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

    @staticmethod
    def _placements_are_current(
        placements: dict, zooms: dict[object, float] | None = None
    ) -> bool:
        """True when every solved placement (and scale) already matches the live state.

        A one-pixel tolerance absorbs rounding jitter from zoom scaling, so a
        repeated drop cannot nudge the layout by a pixel.
        """
        for window, (x, y) in placements.items():
            rect = getattr(window, "rect", None)
            if rect is None:
                return False
            if abs(int(rect.x) - int(x)) > 1 or abs(int(rect.y) - int(y)) > 1:
                return False
            if zooms is not None and window in zooms:
                live_zoom = float(getattr(window, "zoom", 1.0) or 1.0)
                if abs(live_zoom - float(zooms[window])) > 1e-3:
                    return False
        return True

    @staticmethod
    def _drop_on_own_slot(window: object, point: tuple[int, int]) -> bool:
        """True when a drop point falls on the window's own committed slot."""
        target = getattr(window, "_window_tiling_target_rect", None)
        if not isinstance(target, Rect):
            return False
        return bool(target.collidepoint(int(point[0]), int(point[1])))

    def _clear_drag_preview(self, dragged: object, snapshot: _SceneSnapshot | None) -> None:
        """Return peers to their committed positions and drop the latched slot."""
        rects = self._drag_session_rects or {}
        placements = {
            window: (int(rect.x), int(rect.y))
            for window, rect in rects.items()
            if window is not dragged
        }
        if placements:
            self._apply_placements(
                placements,
                snapshot,
                immediate=False,
                skip_windows={dragged},
                zooms=self._drag_session_zooms,
            )
        self._drag_preview_window = None
        self._drag_preview_plan = None
        self._drag_preview_rects = None

    def _restore_drag_session(
        self,
        dragged: object,
        snapshot: _SceneSnapshot | None,
        immediate: bool,
        *,
        demote: set[object],
        promote: set[object],
    ) -> None:
        """Undo a drop that landed on the dragged window's own slot.

        The committed layout captured at drag start is re-applied verbatim, so a
        drag that starts and ends on the same slot (a nudge) cannot re-tile the
        scene or pull a floating window into a peer row.
        """
        rects = self._drag_session_rects or {}
        placements = {window: (int(rect.x), int(rect.y)) for window, rect in rects.items()}
        layers = [list(page) for page in (self._drag_session_layers or [])]
        if layers:
            self._apply_layer_z_order(layers, demote=demote, promote=promote | {dragged})
        if placements:
            self._apply_placements(
                placements,
                snapshot,
                immediate=bool(immediate),
                zooms=self._drag_session_zooms,
            )
        self.reset_drag_preview()

    def _session_rects(self, windows: list[object], dragged: object) -> dict[object, Rect]:
        """Seed rects for the first slot resolution of a drag session."""
        rects: dict[object, Rect] = {}
        for window in windows:
            if window is dragged:
                rects[window] = self._natural_rect(window)
                continue
            committed = self._drag_session_rects.get(window) if self._drag_session_rects else None
            rects[window] = (
                Rect(committed)
                if isinstance(committed, Rect)
                else self._layout_reference_rect(window)
            )
        return rects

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
