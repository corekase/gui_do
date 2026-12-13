from __future__ import annotations

import contextlib
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass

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
    spatial_rows,
)

WINDOW_TILING_ANIMATION_DURATION_SECONDS = 0.5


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
        # The committed page layering at drag start, restored by a drop that
        # lands on the dragged window's own slot.
        self._drag_session_layers: list[list[object]] | None = None
        # Windows visible at the previous solve, for the visibility delta.
        self._last_visible_windows: set[object] = set()
        # Windows sent to the back: pinned first in the packing order so a
        # later drag of another window cannot pull them forward again.
        self._pinned_back: set[object] = set()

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
        """Layout members in scene (z) order, with lowered windows pinned first.

        Pages are z-layers, so the packing order *is* the z-order: a page holds a
        contiguous band of the stack and later pages draw in front. Windows that
        were sent to the back stay pinned at the front of the order (page 0, the
        back page) until they are raised or dropped somewhere, so a later drag
        cannot pull them forward again.
        """
        windows = list(snapshot.windows) if snapshot is not None else list(self._scene_snapshot().windows)
        if not include_hidden:
            windows = [window for window in windows if getattr(window, "visible", False)]
        pinned = [window for window in windows if window in self._pinned_back]
        rest = [window for window in windows if window not in self._pinned_back]
        return pinned + rest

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

    def _cancel_window_motion(self, window: object) -> None:
        tweens = getattr(self.app, "tweens", None)
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(f"window_tiling:{id(window)}")

    @staticmethod
    def _set_window_tiling_target(window: object, target_x: int, target_y: int) -> None:
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        window._window_tiling_target_rect = Rect(int(target_x), int(target_y), int(rect.width), int(rect.height))

    @staticmethod
    def _full_window_rect(window: object) -> Rect:
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        return Rect(rect.x, rect.y, rect.width, rect.height)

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
        force_page_before: set[object] | None = None,
    ) -> tuple[list[Page], set[object]]:
        """Pack into pages of shelves; returns the pages and the too-wide set."""
        return pack_pages(
            order, rects, work, int(self.gap), force_row_before, force_page_before
        )

    def _solve(
        self,
        order: list[object],
        rects: dict[object, Rect],
        work: Rect,
        force_row_before: set[object] | None = None,
        force_page_before: set[object] | None = None,
    ) -> Layout:
        """Pack and position ``order``; the only entry point to the solver."""
        return solve(
            order, rects, work, int(self.gap), force_row_before, force_page_before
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
    ) -> None:
        """Clamp, commit and move every window to its solved target."""
        duration = 0.0 if immediate else WINDOW_TILING_ANIMATION_DURATION_SECONDS
        immediate_set = set(immediate_windows or ())
        skip = skip_windows or set()
        for window, (target_x, target_y) in placements.items():
            if window in skip:
                continue
            clamped_x, clamped_y = self._clamp_target(window, int(target_x), int(target_y), snapshot)
            self._set_window_tiling_target(window, clamped_x, clamped_y)
            current = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
            if duration <= 0.0 or window in immediate_set:
                self._apply_placement_now(window, clamped_x, clamped_y)
            elif (clamped_x, clamped_y) != (int(current.x), int(current.y)):
                self._animate_window_to(window, clamped_x, clamped_y, duration=duration)

    def _place_single_window(
        self,
        window: object,
        work: Rect,
        snapshot: _SceneSnapshot | None,
        immediate: bool,
        immediate_windows: Iterable[object] | None = None,
    ) -> None:
        """Center a lone window in the work area (clamped)."""
        rect = self._full_window_rect(window)
        target = Rect(0, 0, int(rect.width), int(rect.height))
        target.center = work.center
        self._apply_placements(
            {window: (int(target.x), int(target.y))},
            snapshot,
            immediate=immediate,
            immediate_windows=immediate_windows,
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
    ) -> None:
        """Tile the scene's (visible) windows into a centered, non-overlapping packing."""
        snapshot = self._scene_snapshot()
        # A window named as raised is being pulled to the front, so it must lose
        # its "sent to the back" pin *before* the packing order is derived.
        raised = list(raised_windows or ())
        self._pinned_back.difference_update(raised)
        windows = self._ordered_windows(bool(include_hidden), snapshot)
        if (not self.enabled and not force) or not windows:
            return
        work = self._work_area_rect(snapshot)
        if work.width <= 0 or work.height <= 0:
            return
        if len(windows) == 1:
            self._place_single_window(windows[0], work, snapshot, immediate, immediate_windows)
            return

        promoted = set(self._select(raised, windows))
        demoted = set(self._select(demoted_windows, windows))
        newly_shown = set(self._select(newly_visible, windows))

        # A forced visibility relayout may not name the windows that became
        # visible, so always fold in the visibility delta: a window that opened
        # since the previous solve must take part, or it would be mistaken for a
        # pre-existing mid-animation window and never placed.
        visible_now = {window for window in windows if bool(getattr(window, "visible", False))}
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

        rects = self._placement_rects(windows, skipped)

        # The canonical packing is registration order with no forced rows: it
        # consumes sizes only, so repeating it reproduces the same layout
        # (idempotent). Row preservation is opt-in for visibility events, where
        # windows keep their current row as a peer appears or disappears.
        if preserve_existing_rows:
            order, forced = self._row_preserving_plan(windows, newly_shown)
            order = self._pin_first(order)
            preferred = self._solve(order, rects, work, forced)
            clean = self._solve(windows, rects, work)
            layout = self._prefer_clean(preferred, clean, work)
        else:
            # Registration order with no forced rows *is* the clean layout, so
            # there is nothing to compare against: one solve.
            layout = self._solve(windows, rects, work)

        self._apply_layer_z_order(layout.page_layers, demote=demoted, promote=promoted | newly_shown)
        self._apply_placements(
            layout.placements,
            snapshot,
            immediate=bool(immediate),
            immediate_windows=immediate_windows,
            skip_windows=skipped,
        )

    def move_window_to_back(self, window: object, *, immediate: bool = False) -> None:
        """Send a window to the back of the layout: pinned to page 0.

        The window is pinned at the front of the packing order (the back-most
        page), where it is centred alone; the other windows re-tile on the pages
        in front of it. The pin survives later relayouts and drags of other
        windows until the window is raised or dropped somewhere new.
        """
        if window is None:
            return
        self._pinned_back.add(window)
        self.arrange_windows(force=True, demoted_windows=(window,), immediate=immediate)

    def _starts_a_page(self, window: object) -> bool:
        """True when ``window`` is the first member of a non-zero page."""
        for index, page in enumerate(self._last_solve_layers or []):
            if page and page[0] is window:
                return index > 0
        return False

    def _pin_first(self, order: list[object]) -> list[object]:
        """Keep windows sent to the back at the front of the packing order."""
        pinned = [window for window in order if window in self._pinned_back]
        rest = [window for window in order if window not in self._pinned_back]
        return pinned + rest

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
            rect = self._full_window_rect(window)
            if window in skipped:
                stable = getattr(window, "_window_tiling_target_rect", None)
                if isinstance(stable, Rect):
                    rect = Rect(stable)
            rects[window] = rect
        return rects

    def _solved_rects(self, layout: Layout) -> dict[object, Rect]:
        """Absolute rect of every placement, sized from the window itself."""
        rects: dict[object, Rect] = {}
        for window, (x, y) in layout.placements.items():
            size = self._full_window_rect(window)
            rects[window] = Rect(int(x), int(y), int(size.width), int(size.height))
        return rects

    def _layout_has_illegal_overlap(self, layout: Layout, work: Rect) -> bool:
        rects = self._solved_rects(layout)
        return has_same_page_overlap(
            layout.page_layers, rects
        ) or has_illegal_cross_page_overlap(
            layout.page_layers, rects, work, huge_window_allowance=False
        )

    def _prefer_clean(self, preferred: Layout, clean: Layout, work: Rect) -> Layout:
        """Prefer the canonical re-tile only when the preferred layout is worse.

        The clean layout wins when it is overlap-free, needs no more pages, and
        the preferred layout either overlaps or strands a window that could be
        grouped. A huge window that legitimately owns its page (backdrop) is not
        counted as stranded.
        """
        if len(clean.pages) > len(preferred.pages):
            return preferred
        if self._layout_has_illegal_overlap(clean, work):
            return preferred
        if self._layout_has_illegal_overlap(preferred, work):
            return clean
        if self._stranded_windows(preferred, work) and not self._stranded_windows(clean, work):
            return clean
        return preferred

    def _stranded_windows(self, layout: Layout, work: Rect) -> set[object]:
        """Windows alone on a page that are small enough to share one."""
        rects = self._solved_rects(layout)
        area_limit = 0.5 * int(work.width) * int(work.height)
        return {
            window
            for window in isolated_windows(layout.page_layers)
            if rects[window].width * rects[window].height <= area_limit
        }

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
        if containing:
            # Prefer the frontmost row (what the user sees on top), so a large
            # backdrop window behind a foreground row never steals the drop.
            target = max(containing, key=lambda band: band.z_rank)
            index = target.start_index
            for window in target.row:
                if drop_x <= int(layout_rects[window].centerx):
                    break
                index += 1
            order = reading_order[:index] + [moving_window] + reading_order[index:]
            # Joining an existing row: no forced break.
            return order, set()

        # The drop is in empty vertical space -> create a NEW row above, below,
        # or between existing rows. Find the row position by comparing the drop
        # against each row's vertical center line.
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

        order = reading_order[:index] + [moving_window] + reading_order[index:]
        force: set[object] = {moving_window}
        # Force the following window (head of the next row) to break too, so the
        # new row stays isolated instead of absorbing the moving window.
        if index < len(reading_order):
            force.add(reading_order[index])
        return order, force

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
    ) -> None:
        snapshot = self._scene_snapshot()
        self._pinned_back.discard(window)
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
            self._place_single_window(windows[0], work, snapshot, immediate, None)
            return

        rects = self._drop_rects(windows, window)
        others = [other for other in windows if other is not window]
        point = self._resolve_drop_point(window, drop_point, work)

        demoted = set(self._select(demoted_windows, windows))
        promoted = set(self._select(promoted_windows, windows))

        # A drop on the window's own slot is a no-op: restore the committed
        # layout captured at drag start instead of re-inserting the window into
        # a peer row (a tiny drag must not re-tile the scene).
        if self._drag_session_rects is not None and self._drop_on_own_slot(window, point):
            self._restore_drag_session(window, snapshot, immediate, demote=demoted, promote=promoted)
            return

        order, forced = self._insertion_plan_for_drop(window, point, others, rects, snapshot.z_rank)
        order = self._pin_first(order)
        # A pinned (lowered) window owns page 0. A drop that starts a new row
        # after it must start a new page, or it would land on a lower shelf of
        # the pinned page and cover a peer.
        page_break: set[object] = set()
        index_of_drop = order.index(window)
        if index_of_drop + 1 < len(order) and self._starts_a_page(order[index_of_drop + 1]):
            # The window it was spliced in front of begins a new page, so the
            # dropped window must begin that page too instead of filling the
            # previous page's shelf.
            page_break = {window}

        layout = self._solve(order, rects, work, forced, page_break)
        # A window that already floats alone on its page stays floating: prefer a
        # layout that leaves it on its own page (its centred slot) instead of
        # merging it into a peer row. An explicit "lower" instead lands in its
        # own back slot, so isolation is acceptable there too. A drop that
        # deliberately starts a new row at the work-area edge keeps that slot
        # even when the window ends up alone.
        was_isolated = self._was_isolated_on_its_page(window)
        keep_isolation = was_isolated or window in demoted
        if was_isolated and window not in isolated_windows(layout.page_layers):
            isolating = self._first_isolating_clean(windows, window, rects, work)
            if isolating is not None:
                layout = isolating
        if not self._is_acceptable(layout, window, work, keep_isolation=keep_isolation):
            # A top/left (or bottom/right) edge drop that starts a new row can
            # be forced onto its own page by a page break, which the acceptance
            # rule rejects as "stranded". First try the same slot order without
            # the forced break: the window then joins the edge row at the
            # requested position (leftmost/rightmost) when it fits. If it
            # provably cannot share that row's page, keep its own row/page at
            # the edge -- a deliberate edge drop preserves its location.
            joined = None
            if window in forced:
                candidate = self._solve(order, rects, work)
                if self._is_acceptable(candidate, window, work, keep_isolation=keep_isolation):
                    joined = candidate
            if joined is not None:
                layout = joined
            else:
                clean = self._first_acceptable_clean(
                    windows, window, rects, work, keep_isolation=keep_isolation
                )
                if clean is not None:
                    layout = clean

        self._apply_layer_z_order(layout.page_layers, demote=demoted, promote=promoted)
        self._apply_placements(layout.placements, snapshot, immediate=bool(immediate))
        self.reset_drag_preview()

    def _drop_rects(self, windows: list[object], dragged: object) -> dict[object, Rect]:
        """Reference rects for drop resolution.

        The dragged window reports where the user dropped it; every other window
        reports its committed position from before the drag started, so preview
        animations cannot move the resolved slot.
        """
        rects: dict[object, Rect] = {}
        for window in windows:
            if window is dragged:
                rects[window] = self._full_window_rect(window)
                continue
            committed = None
            if self._drag_session_rects is not None:
                committed = self._drag_session_rects.get(window)
            if isinstance(committed, Rect):
                rects[window] = Rect(committed)
            else:
                rects[window] = self._layout_reference_rect(window)
        return rects

    def _is_acceptable(
        self,
        layout: Layout,
        dragged: object,
        work: Rect,
        *,
        keep_isolation: bool = False,
    ) -> bool:
        """True when a layout may be committed after a drop.

        The dragged window must be grouped (never *stranded* alone on its page)
        and no illegal overlap may exist (S-22). ``keep_isolation`` is set when
        the window already owned its page before the drop: a window that floats
        alone over a backdrop is not "stranded" by staying that way.
        """
        rects = self._solved_rects(layout)
        if has_same_page_overlap(layout.page_layers, rects):
            return False
        # A dropped window that shares a page with peers must also not cover an
        # ordinary window on another page; a window floating alone on its page
        # legitimately layers over the pages below it.
        dragged_rect = rects.get(dragged)
        if dragged_rect is not None and dragged not in isolated_windows(layout.page_layers):
            area_limit = 0.5 * int(work.width) * int(work.height)
            if dragged_rect.width * dragged_rect.height <= area_limit:
                isolated = isolated_windows(layout.page_layers)
                for window, rect in rects.items():
                    if window is dragged or rect.width * rect.height > area_limit:
                        continue
                    if window in isolated:
                        continue  # a window alone on its page layers by design
                    if dragged_rect.colliderect(rect):
                        return False
        # Cross-page overlap is the layer model itself (a page-filling backdrop
        # necessarily overlaps the pages in front of it), so it is not a defect;
        # only collisions inside one page are.
        return keep_isolation or dragged not in isolated_windows(layout.page_layers)

    def _was_isolated_on_its_page(self, window: object) -> bool:
        """True when ``window`` owned its page in the last committed layout."""
        layers = self._last_solve_layers or []
        return bool(layers) and window in isolated_windows(layers)

    def _clean_candidate_orders(
        self, windows: list[object], dragged: object
    ) -> list[list[object]]:
        """Distinct deterministic packing orders to try as clean layouts."""
        others = [window for window in windows if window is not dragged]
        orders: list[list[object]] = [list(windows)]
        orders.extend(
            others[:index] + [dragged] + others[index:] for index in range(len(others) + 1)
        )
        by_area = sorted(
            windows,
            key=lambda window: (
                self._full_window_rect(window).width * self._full_window_rect(window).height
            ),
            reverse=True,
        )
        orders.append(by_area)
        orders.append(list(reversed(by_area)))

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
        keep_isolation: bool = False,
    ) -> Layout | None:
        """First canonical packing that accepts the dragged window, if any."""
        for order in self._clean_candidate_orders(windows, dragged):
            layout = self._solve(order, rects, work)
            if self._is_acceptable(layout, dragged, work, keep_isolation=keep_isolation):
                return layout
        return None

    def _first_isolating_clean(
        self,
        windows: list[object],
        dragged: object,
        rects: dict[object, Rect],
        work: Rect,
    ) -> Layout | None:
        """First canonical packing that keeps ``dragged`` alone on its page."""
        for order in self._clean_candidate_orders(windows, dragged):
            layout = self._solve(order, rects, work)
            if dragged not in isolated_windows(layout.page_layers):
                continue
            if self._is_acceptable(layout, dragged, work, keep_isolation=True):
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

        if self._was_isolated_on_its_page(window):
            # A floating window keeps its own page; there is no slot to reveal.
            return

        others = [other for other in windows if other is not window]
        latched = (
            self._drag_preview_window is window
            and self._drag_preview_rects is not None
            and set(self._drag_preview_rects) == set(others)
        )
        reference = (
            self._drag_preview_rects if latched else self._session_rects(windows, window)
        )
        order, forced = self._insertion_plan_for_drop(
            window, pointer_point, others, reference, snapshot.z_rank
        )
        plan = (tuple(order), frozenset(forced))
        if latched and plan == self._drag_preview_plan:
            return

        rects = {item: self._full_window_rect(item) for item in windows}
        layout = self._solve(order, rects, work, forced)
        self._apply_placements(layout.placements, snapshot, immediate=False, skip_windows={window})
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
            rects[window] = (
                Rect(target) if isinstance(target, Rect) else self._layout_reference_rect(window)
            )
        self._drag_session_rects = rects
        self._drag_session_layers = [list(page) for page in (self._last_solve_layers or [])]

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
                placements, snapshot, immediate=False, skip_windows={dragged}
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
            self._apply_placements(placements, snapshot, immediate=bool(immediate))
        self.reset_drag_preview()

    def _session_rects(self, windows: list[object], dragged: object) -> dict[object, Rect]:
        """Seed rects for the first slot resolution of a drag session."""
        rects: dict[object, Rect] = {}
        for window in windows:
            if window is dragged:
                rects[window] = self._full_window_rect(window)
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
        relayout: bool = True,
    ) -> None:
        if gap is not None:
            self.gap = max(0, int(gap))
        if padding is not None:
            self.padding = max(0, int(padding))
        if avoid_task_panel is not None:
            self.avoid_task_panel = bool(avoid_task_panel)
        if relayout and self.enabled:
            self.arrange_windows()
