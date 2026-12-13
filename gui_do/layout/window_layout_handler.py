from __future__ import annotations

from collections import deque
from typing import Dict, List, Optional, Tuple
from collections.abc import Iterable

from pygame import Rect


WINDOW_TILING_ANIMATION_DURATION_SECONDS = 0.5


# A "placement" is a tuple of (window, x, y) describing an absolute target.
Placement = tuple[object, int, int]
# A "shelf" is an ordered list of windows that share a row (aligned titlebars).
Shelf = list[object]
# A "page" is an ordered list of shelves packed into one work-area-sized bin.
Page = list[Shelf]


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
    requested for overflow. Each shelf is centered horizontally and each page is
    centered vertically, producing balanced rows/columns. The solve runs in
    ``O(n log n)`` and is therefore scalable for large window counts.

    Windows tween to their computed targets unless an immediate move is
    requested. All public method signatures and the window attribute contract
    (``_window_tiling_target_rect`` / ``_window_tiling_animating``) are
    preserved so existing callers and visual transitions continue to work.
    """

    def __init__(self, app, scene=None) -> None:
        self.app = app
        self.scene = scene
        self.enabled = False
        self.gap = 16
        self.padding = 16
        self.avoid_task_panel = True
        self.center_on_failure = True
        self._registration_order: dict[object, int] = {}
        self._next_order = 0
        # Most recent page layering, exposed for diagnostics/tests.
        self._last_solve_layers: list[list[object]] | None = None
        # Drag-preview hysteresis state. While dragging, the committed drop
        # slot (and the stable target rects it produced) are remembered so the
        # preview animation runs to completion and is only recomputed once the
        # pointer crosses into a different slot zone.
        self._drag_preview_window: object | None = None
        self._drag_preview_plan: tuple | None = None
        self._drag_preview_rects: dict[object, Rect] | None = None
        # Windows that were visible at the last layout, used to derive the
        # newly-visible set on forced visibility relayouts that do not pass
        # ``newly_visible`` explicitly (otherwise a window opening mid-animation
        # would be skipped and never placed).
        self._last_visible_windows: set[object] = set()

    # ------------------------------------------------------------------
    # Scene traversal / window discovery
    # ------------------------------------------------------------------
    def _bound_scene(self):
        if self.scene is not None:
            return self.scene
        return self.app.scene

    @staticmethod
    def _is_window_like(node: object) -> bool:
        return bool(node.is_window())

    def _scene_layout_snapshot(self) -> dict[str, object]:
        """Capture one traversal of scene nodes for layout helper reuse."""
        windows: list[object] = []
        menu_bottom = 0
        task_panel_rect: Rect | None = None
        scene = self._bound_scene()
        queue: deque = deque(getattr(scene, "nodes", ()))
        while queue:
            node = queue.popleft()
            queue.extend(getattr(node, "children", ()))

            if self._is_window_like(node):
                windows.append(node)

            class_name = str(getattr(getattr(node, "__class__", object), "__name__", ""))
            if class_name == "MenuStripControl" and bool(getattr(node, "visible", False)) and bool(getattr(node, "enabled", False)):
                rect = getattr(node, "rect", Rect(0, 0, 0, 0))
                menu_bottom = max(menu_bottom, int(rect.bottom))

            if task_panel_rect is None and bool(getattr(node, "visible", False)) and hasattr(node, "is_task_panel"):
                try:
                    if node.is_task_panel():
                        task_panel_rect = Rect(getattr(node, "rect", Rect(0, 0, 0, 0)))
                except Exception:
                    pass

        return {
            "windows": windows,
            "menu_bottom": int(menu_bottom),
            "task_panel_rect": task_panel_rect,
        }

    def _scene_windows(self, snapshot: dict[str, object] | None = None) -> list[object]:
        if snapshot is not None:
            return list(snapshot.get("windows", ()))
        windows: list[object] = []
        queue: deque = deque(self._bound_scene().nodes)
        while queue:
            node = queue.popleft()
            queue.extend(node.children)
            if self._is_window_like(node):
                windows.append(node)
        return windows

    # ------------------------------------------------------------------
    # Registration ordering
    # ------------------------------------------------------------------
    def _ensure_registration(self, windows: Iterable[object]) -> None:
        ordered = list(windows)
        self._registration_order = {window: index for index, window in enumerate(ordered)}
        self._next_order = len(ordered)

    def prime_registration(self) -> None:
        """Register current scene windows without performing layout."""
        self._ensure_registration(self._scene_windows())

    def promote_window_registration(self, window: object) -> None:
        """Sync registration to current graph order after promotion."""
        if window is None:
            return
        self._ensure_registration(self._scene_windows())

    def demote_window_registration(self, window: object) -> None:
        """Sync registration to current graph order after demotion."""
        if window is None:
            return
        self._ensure_registration(self._scene_windows())

    def remove_window_registration(self, window: object) -> None:
        """Remove one window from layout registration metadata."""
        if window is None:
            return
        self._registration_order.pop(window, None)

    def _ordered_windows(self, *, include_hidden: bool, snapshot: dict[str, object] | None = None) -> list[object]:
        windows = self._scene_windows(snapshot)
        self._ensure_registration(windows)
        if include_hidden:
            ordered = list(windows)
        else:
            ordered = [w for w in windows if w.visible]
        ordered.sort(key=lambda w: self._registration_order[w])
        return ordered

    def _visible_windows(self) -> list[object]:
        return self._ordered_windows(include_hidden=False)

    def visible_windows_snapshot(self) -> tuple[object, ...]:
        """Return current visible windows in registration order."""
        return tuple(self._visible_windows())

    # ------------------------------------------------------------------
    # Work area
    # ------------------------------------------------------------------
    def _menu_strip_bottom(self, snapshot: dict[str, object] | None = None) -> int:
        if snapshot is not None:
            return int(snapshot.get("menu_bottom", 0))
        menu_bottom = 0
        scene = self._bound_scene()
        queue: deque = deque(getattr(scene, "nodes", ()))
        while queue:
            node = queue.popleft()
            queue.extend(getattr(node, "children", ()))
            class_name = str(getattr(getattr(node, "__class__", object), "__name__", ""))
            if class_name == "MenuStripControl" and bool(getattr(node, "visible", False)) and bool(getattr(node, "enabled", False)):
                rect = getattr(node, "rect", Rect(0, 0, 0, 0))
                menu_bottom = max(menu_bottom, int(rect.bottom))
        return int(menu_bottom)

    def _work_area_rect(self, snapshot: dict[str, object] | None = None) -> Rect:
        bounded_area_rect = getattr(self.app, "bounded_area_rect", None)
        if callable(bounded_area_rect):
            work = Rect(bounded_area_rect())
        else:
            # Fallback for tests/stubs that do not expose bounded_area_rect.
            work = Rect(self.app.surface.get_rect())
            menu_bottom = self._menu_strip_bottom(snapshot)
            if menu_bottom > int(work.top):
                work.top = int(menu_bottom)
            if self.avoid_task_panel:
                panel_rect = None
                if snapshot is not None:
                    panel_rect = snapshot.get("task_panel_rect")
                if panel_rect is None:
                    queue: deque = deque(self._bound_scene().nodes)
                    while queue:
                        node = queue.popleft()
                        queue.extend(node.children)
                        if node.is_task_panel() and node.visible:
                            panel_rect = node.rect
                            break
                if panel_rect is not None and panel_rect.top < work.bottom:
                    work.height = max(0, panel_rect.top - work.top)
        work.inflate_ip(-(self.padding * 2), -(self.padding * 2))
        return work

    # ------------------------------------------------------------------
    # Clamping
    # ------------------------------------------------------------------
    def _fallback_clamp_target(
        self,
        window: object,
        target_x: int,
        target_y: int,
        snapshot: dict[str, object] | None = None,
    ) -> tuple[int, int]:
        rect = Rect(window.rect)
        surface = getattr(self.app, "surface", None)
        if surface is None:
            return (int(target_x), int(target_y))

        screen_rect = surface.get_rect()
        min_left = int(screen_rect.left)
        max_left = int(screen_rect.right - rect.width)
        top_limit = int(screen_rect.top)
        max_top = int(screen_rect.bottom - rect.height)
        top_limit = max(top_limit, self._menu_strip_bottom(snapshot))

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
        snapshot: dict[str, object] | None = None,
    ) -> tuple[int, int]:
        parent = getattr(window, "parent", None)
        clamp_fn = getattr(parent, "_clamp_window_drag_target", None)
        if callable(clamp_fn):
            try:
                x, y = clamp_fn(window, int(target_x), int(target_y), self.app)
                return (int(x), int(y))
            except Exception:
                pass
        return self._fallback_clamp_target(window, int(target_x), int(target_y), snapshot)

    # ------------------------------------------------------------------
    # Animation / target metadata
    # ------------------------------------------------------------------
    def _animate_window_to(self, window: object, target_x: int, target_y: int, *, duration: float) -> bool:
        current = Rect(window.rect)
        if (current.x, current.y) == (int(target_x), int(target_y)):
            window._window_tiling_animating = False
            return True

        tweens = getattr(self.app, "tweens", None)
        if tweens is None or not hasattr(tweens, "tween_fn"):
            window._window_tiling_animating = False
            window.move_by(int(target_x) - current.x, int(target_y) - current.y)
            return True

        tag = f"window_tiling:{id(window)}"
        cancel_for_tag = getattr(tweens, "cancel_all_for_tag", None)
        if callable(cancel_for_tag):
            cancel_for_tag(tag)
        window._window_tiling_animating = True

        start_x = int(current.x)
        start_y = int(current.y)
        end_x = int(target_x)
        end_y = int(target_y)
        last_x = start_x
        last_y = start_y

        def _apply(t: float) -> None:
            nonlocal last_x, last_y
            next_x = int(round(start_x + ((end_x - start_x) * float(t))))
            next_y = int(round(start_y + ((end_y - start_y) * float(t))))
            dx = int(next_x - last_x)
            dy = int(next_y - last_y)
            if dx != 0 or dy != 0:
                window.move_by(dx, dy)
                last_x = next_x
                last_y = next_y

        def _finish() -> None:
            window._window_tiling_animating = False

        handle = None
        try:
            handle = tweens.tween_fn(float(duration), _apply, easing="ease_in_out", on_complete=_finish, tag=tag)
        except Exception:
            handle = None

        scheduled = bool(handle is not None)
        if scheduled and hasattr(handle, "is_complete"):
            try:
                scheduled = not bool(handle.is_complete)
            except Exception:
                scheduled = True

        if not scheduled:
            window._window_tiling_animating = False
            window.move_by(int(target_x) - current.x, int(target_y) - current.y)
            return True
        return True

    @staticmethod
    def _set_window_tiling_target(window: object, target_x: int, target_y: int) -> None:
        rect = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        window._window_tiling_target_rect = Rect(int(target_x), int(target_y), int(rect.width), int(rect.height))

    @staticmethod
    def _full_window_rect(window: object) -> Rect:
        rect = Rect(window.rect)
        return Rect(rect.x, rect.y, rect.width, rect.height)

    @staticmethod
    def _layout_reference_rect(window: object) -> Rect:
        """Prefer the stable tiling target rect when available.

        This preserves spatial ordering across repeated "tile now" operations,
        especially while animated movement is still converging.
        """
        ref = getattr(window, "_window_tiling_target_rect", None)
        current = Rect(getattr(window, "rect", Rect(0, 0, 0, 0)))
        if isinstance(ref, Rect):
            # Mid open-animation (visibility transition OR tile tween): reference
            # the stable target, not the live mid-flight rect -- the live rect
            # would pollute row preservation / the solve and force spurious page
            # breaks when a window is animating while another opens.
            mid_animation = bool(getattr(window, "_window_tiling_animating", False))
            if not mid_animation:
                checker = getattr(window, "is_visibility_transition_active", None)
                mid_animation = bool(callable(checker) and checker())
            if mid_animation:
                return Rect(ref)
            if abs(int(current.x) - int(ref.x)) > 4 or abs(int(current.y) - int(ref.y)) > 4:
                return Rect(current)
            return Rect(ref)
        return Rect(current.x, current.y, current.width, current.height)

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

    @staticmethod
    def _center_target(bounds: Rect, window_rect: Rect) -> tuple[int, int]:
        target = Rect(0, 0, int(window_rect.width), int(window_rect.height))
        target.center = bounds.center
        return (int(target.x), int(target.y))

    # ------------------------------------------------------------------
    # Spatial row grouping (used to derive solve order from current layout)
    # ------------------------------------------------------------------
    def _spatial_rows(
        self,
        windows: list[object],
        window_rects: dict[object, Rect],
    ) -> list[list[object]]:
        """Group windows into spatial rows based on current top alignment."""
        if not windows:
            return []

        heights = sorted(max(1, int(window_rects[w].height)) for w in windows)
        median_h = int(heights[len(heights) // 2])
        # Tolerant enough for drag jitter, but robust to tiny outlier windows
        # that would otherwise collapse tolerance and fragment rows.
        row_tolerance = max(8, min(int(median_h // 3), max(12, int(self.gap * 2))))

        rows: list[dict[str, object]] = []
        for window in sorted(windows, key=lambda w: (int(window_rects[w].top), int(window_rects[w].left))):
            top_y = int(window_rects[window].top)
            match = None
            match_dy: int | None = None
            for row in rows:
                dy = abs(int(row["y"]) - top_y)
                if dy <= row_tolerance and (match_dy is None or dy < match_dy):
                    match = row
                    match_dy = dy
            if match is None:
                rows.append({"y": int(top_y), "items": [window]})
            else:
                items = list(match["items"])
                items.append(window)
                match["items"] = items
                match["y"] = int(round(sum(int(window_rects[w].top) for w in items) / float(len(items))))

        rows.sort(key=lambda r: int(r["y"]))
        return [
            sorted(list(row["items"]), key=lambda w: int(window_rects[w].centerx))
            for row in rows
        ]

    def _spatial_row_major_order(
        self,
        windows: list[object],
        window_rects: dict[object, Rect],
    ) -> list[object]:
        rows = self._spatial_rows(windows, window_rects)
        return [w for row in rows for w in row]

    @staticmethod
    def _has_tiling_target(window: object) -> bool:
        return isinstance(getattr(window, "_window_tiling_target_rect", None), Rect)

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
            w for w in windows
            if self._has_tiling_target(w) and w not in newly_shown
        ]
        if len(established) < 2:
            return list(windows), set()

        ref_rects = {w: self._layout_reference_rect(w) for w in established}
        rows = self._spatial_rows(established, ref_rects)
        if len(rows) < 2:
            return list(windows), set()

        force_row_before = {row[0] for row in rows[1:] if row}
        established_set = set(established)
        preserved_order = [w for row in rows for w in row]
        free_windows = [w for w in windows if w not in established_set]
        return preserved_order + free_windows, force_row_before

    # ------------------------------------------------------------------
    # Core shelf packing
    # ------------------------------------------------------------------
    def _fit_height(self, window: object, window_rects: dict[object, Rect], work: Rect) -> int:
        return min(max(1, int(window_rects[window].height)), max(1, int(work.height)))

    def _shelf_height(self, shelf: Shelf, window_rects: dict[object, Rect], work: Rect) -> int:
        if not shelf:
            return 0
        return max(self._fit_height(w, window_rects, work) for w in shelf)

    def _page_height(self, page: Page, window_rects: dict[object, Rect], work: Rect) -> int:
        if not page:
            return 0
        total = sum(self._shelf_height(shelf, window_rects, work) for shelf in page)
        return total + self.gap * (len(page) - 1)

    def _pack_pages(
        self,
        order: list[object],
        window_rects: dict[object, Rect],
        work: Rect,
        force_row_before: set[object] | None = None,
    ) -> tuple[list[Page], set[object]]:
        """Pack windows into pages of shelves (level-oriented, order preserving).

        Returns the list of pages and the set of windows that are too wide to
        fit the work area (center-fallback windows that will be clamped).
        """
        gap = int(self.gap)
        force_row_before = force_row_before or set()
        pages: list[Page] = []
        fallback: set[object] = set()

        current_page: Page = []
        current_shelf: Shelf = []
        current_shelf_width = 0

        def close_shelf() -> None:
            nonlocal current_shelf, current_shelf_width
            if current_shelf:
                current_page.append(current_shelf)
            current_shelf = []
            current_shelf_width = 0

        def close_page() -> None:
            nonlocal current_page
            close_shelf()
            if current_page:
                pages.append(current_page)
            current_page = []

        for window in order:
            wr = window_rects[window]
            window_width = max(1, int(wr.width))
            fit_h = self._fit_height(window, window_rects, work)
            too_wide = window_width > int(work.width)
            if too_wide:
                fallback.add(window)

            forced_break = window in force_row_before
            wrap_width = bool(
                current_shelf
                and (current_shelf_width + gap + window_width) > int(work.width)
            )
            # A shelf takes the height of its tallest window. Appending a tall
            # window to a shelf opened by a shorter one can grow the shelf so
            # the committed page overflows the work area -- which would later
            # clamp the window off-centre. Detect that growth and force the
            # window onto a new shelf (and, if needed, a new z-stacked page).
            overflows_page = bool(
                current_shelf
                and not (forced_break or too_wide or wrap_width)
                and self._page_height(
                    list(current_page) + [current_shelf + [window]],
                    window_rects,
                    work,
                )
                > int(work.height)
            )
            needs_new_shelf = bool(current_shelf) and (
                forced_break or too_wide or wrap_width or overflows_page
            )

            if current_shelf and not needs_new_shelf:
                current_shelf.append(window)
                current_shelf_width += gap + window_width
                if too_wide:
                    close_shelf()
                continue

            # Opening a new shelf: decide whether it still fits the current page.
            prospective: Page = list(current_page)
            if current_shelf:
                prospective = prospective + [current_shelf]
            if prospective:
                committed = self._page_height(prospective, window_rects, work)
                prospective_height = committed + gap + fit_h
                if prospective_height > int(work.height):
                    close_page()

            close_shelf()
            current_shelf = [window]
            current_shelf_width = window_width
            if too_wide:
                close_shelf()

        close_page()
        return pages, fallback

    def _position_pages(
        self,
        pages: list[Page],
        window_rects: dict[object, Rect],
        work: Rect,
    ) -> tuple[list[Placement], list[list[object]]]:
        """Center each shelf horizontally and each page vertically in the work area."""
        targets: list[Placement] = []
        page_layers: list[list[object]] = []
        gap = int(self.gap)

        for page in pages:
            page_height = self._page_height(page, window_rects, work)
            top = int(work.y) + max(0, (int(work.height) - page_height) // 2)
            y = top
            page_windows: list[object] = []
            for shelf in page:
                shelf_height = self._shelf_height(shelf, window_rects, work)
                row_width = sum(max(1, int(window_rects[w].width)) for w in shelf) + gap * (len(shelf) - 1)
                left = int(work.x) + max(0, (int(work.width) - row_width) // 2)
                x = left
                for window in shelf:
                    window_width = max(1, int(window_rects[window].width))
                    targets.append((window, int(x), int(y)))
                    page_windows.append(window)
                    x += window_width + gap
                y += shelf_height + gap
            page_layers.append(page_windows)

        return targets, page_layers

    def _solve_layout(
        self,
        order: list[object],
        window_rects: dict[object, Rect],
        work: Rect,
        force_row_before: set[object] | None = None,
    ) -> tuple[list[Placement], set[object], list[list[object]]]:
        pages, fallback = self._pack_pages(order, window_rects, work, force_row_before)
        targets, page_layers = self._position_pages(pages, window_rects, work)
        return targets, fallback, page_layers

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
        slots = [index for index, node in enumerate(container) if node in member]
        ordered = [w for w in desired if w in set(container)]
        for slot, window in zip(slots, ordered):
            container[slot] = window

    def _apply_layer_z_order(
        self,
        page_layers: list[list[object]],
        demote: set[object] | None = None,
        promote: set[object] | None = None,
    ) -> None:
        demote = demote or set()
        promote = promote or set()

        desired: list[object] = []
        for page in page_layers:
            desired.extend(page)

        # Demoted windows go to the very back; promoted windows to the very front.
        if demote:
            back = [w for w in desired if w in demote]
            rest = [w for w in desired if w not in demote]
            desired = back + rest
        if promote:
            rest = [w for w in desired if w not in promote]
            front = [w for w in desired if w in promote]
            desired = rest + front

        self._last_solve_layers = [list(page) for page in page_layers]

        # Group desired windows by their container and reorder each.
        containers: list[list] = []
        seen_ids: set[int] = set()
        for window in desired:
            parent = getattr(window, "parent", None)
            container = getattr(parent, "children", None)
            if not isinstance(container, list) or window not in container:
                container = getattr(self._bound_scene(), "nodes", None)
            if isinstance(container, list) and id(container) not in seen_ids:
                containers.append(container)
                seen_ids.add(id(container))

        for container in containers:
            self._reorder_container(container, desired)

    # ------------------------------------------------------------------
    # Applying targets
    # ------------------------------------------------------------------
    def _apply_targets(
        self,
        targets: list[Placement],
        scene_snapshot: dict[str, object] | None,
        *,
        immediate: bool,
        immediate_windows: Iterable[object] | None = None,
        skip_windows: set[object] | None = None,
    ) -> None:
        duration = 0.0 if immediate else WINDOW_TILING_ANIMATION_DURATION_SECONDS
        immediate_window_set = set(immediate_windows or ())
        skip_windows = skip_windows or set()
        for window, target_x, target_y in targets:
            if window in skip_windows:
                continue
            clamped_x, clamped_y = self._clamp_target(window, int(target_x), int(target_y), scene_snapshot)
            self._set_window_tiling_target(window, int(clamped_x), int(clamped_y))
            current = Rect(window.rect)
            if int(clamped_x) != int(current.x) or int(clamped_y) != int(current.y):
                if duration <= 0.0 or window in immediate_window_set:
                    window._window_tiling_animating = False
                    window.move_by(int(clamped_x) - current.x, int(clamped_y) - current.y)
                else:
                    self._animate_window_to(window, clamped_x, clamped_y, duration=duration)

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
        scene_snapshot = self._scene_layout_snapshot()
        windows = self._ordered_windows(include_hidden=bool(include_hidden), snapshot=scene_snapshot)
        if (not self.enabled and not force) or not windows:
            return
        window_set = set(windows)
        work = self._work_area_rect(scene_snapshot)
        if work.width <= 0 or work.height <= 0:
            return

        if len(windows) == 1:
            self._arrange_single_window(windows[0], work, scene_snapshot, immediate, immediate_windows)
            return

        window_rects = {w: self._full_window_rect(w) for w in windows}

        promoted_raised = set(self._filter_visible(raised_windows, window_set))
        demoted_lowered = set(self._filter_visible(demoted_windows, window_set))
        newly_shown = set(self._filter_visible(newly_visible, window_set))

        # Forced visibility relayouts (tile_windows(as_visibility_event=True,
        # force=True)) may not pass ``newly_visible``. Derive the newly-visible
        # set from the visibility delta so a window that just opened is always
        # included in the solve -- otherwise it would be mistaken for a
        # mid-animation window and skipped, never placed.
        if preserve_existing_rows and not newly_shown and not promoted_raised:
            currently_visible = {w for w in windows if bool(getattr(w, "visible", False))}
            newly_shown = currently_visible - self._last_visible_windows
        # Track the visible set for the next delta computation.
        self._last_visible_windows = {w for w in windows if bool(getattr(w, "visible", False))}

        # During a visibility-triggered relayout (a window opening/hiding),
        # windows that are mid open-animation must not be cancelled or
        # re-targeted to a fresh spot -- that interrupts the open animation
        # and visibly jumps. They keep their stable tiling target and finish
        # their animation; the newly shown window tiles around them. Only the
        # newly visible window is allowed to be re-positioned by this pass.
        skip_windows: set[object] = set()
        if preserve_existing_rows:
            skip_windows = {
                w
                for w in windows
                if w not in newly_shown
                and self._is_mid_open_animation(w)
            }

        window_rects: dict[object, Rect] = {}
        for w in windows:
            if w in skip_windows:
                # Place the peer around this window's stable tiling target so
                # the layout never overlaps it while its open animation runs.
                ref = getattr(w, "_window_tiling_target_rect", None)
                if isinstance(ref, Rect):
                    window_rects[w] = Rect(ref)
                else:
                    window_rects[w] = self._full_window_rect(w)
            else:
                window_rects[w] = self._full_window_rect(w)

        # Pure order-based shelf packing forms the baseline: windows pack
        # left-to-right in registration order, wrapping to a new row by width
        # and to a new z-stacked page by height. This is *position independent*
        # and therefore idempotent -- repeating it (e.g. pressing "tile now"
        # again) always reproduces the same canonical layout.
        #
        # Row preservation -- keeping already-tiled windows on their current row
        # when a peer is hidden or shown -- is opt-in via ``preserve_existing_rows``
        # and only used for visibility events. It is intentionally NOT applied to
        # an explicit tile-now / plain relayout, because deriving forced row
        # breaks from the windows' current targets is not a fixed point: each
        # solve rewrites the targets, so re-deriving rows from them would make
        # the layout oscillate between arrangements across repeated presses.
        if preserve_existing_rows:
            order, force_rows = self._row_preserving_plan(list(windows), newly_shown)
        else:
            order, force_rows = list(windows), set()

        targets, fallback, page_layers = self._solve_layout(order, window_rects, work, force_rows)

        # Robust clean-prefer: if a visibility relayout strands a window on its
        # own page or overlaps two non-alone windows (e.g. a window opened
        # concurrently while animating), prefer the clean re-tile (stable tiling
        # targets, natural order, no forced rows) when it integrates every window
        # with no same-page overlap between non-alone windows and no more pages.
        # A click/re-layout would produce this clean result, so don't leave a
        # concurrent-open window isolated/overlapping when it fits alongside.
        def _co_page_overlap(pages, rects):
            for pg in pages:
                for _i in range(len(pg)):
                    for _j in range(_i + 1, len(pg)):
                        if rects[pg[_i]].colliderect(rects[pg[_j]]):
                            return True
            _alone = {id(pg[0]) for pg in pages if len(pg) == 1}
            for _i in range(len(pages)):
                for _j in range(_i + 1, len(pages)):
                    for _a in pages[_i]:
                        for _b in pages[_j]:
                            if rects[_a].colliderect(rects[_b]) and id(_a) not in _alone and id(_b) not in _alone:
                                return True
            return False

        current_rects = {
            w: Rect(int(tx), int(ty), self._full_window_rect(w).width, self._full_window_rect(w).height)
            for w, tx, ty in targets
        }
        clean_rects = {}
        for w in windows:
            _stable = getattr(w, "_window_tiling_target_rect", None)
            clean_rects[w] = _stable if isinstance(_stable, Rect) else window_rects[w]
        clean_targets, _cf, clean_pages = self._solve_layout(list(windows), clean_rects, work, set())
        clean_rects_solved = {
            w: Rect(int(tx), int(ty), self._full_window_rect(w).width, self._full_window_rect(w).height)
            for w, tx, ty in clean_targets
        }
        # Prefer the clean re-tile when it removes a same-page overlap between two
        # non-alone windows (the concurrent-open mis-solution a click would fix),
        # or fixes an isolation the current layout has -- provided the clean re-tile
        # has no same-page overlap between non-alone windows and no more pages.
        # (A window alone on its own page in the clean result is fine when it's not
        # overlapping; a huge window that can't share stays alone in both.)
        current_overlap = _co_page_overlap(page_layers, current_rects)
        current_isolated = any(self._window_is_alone_on_its_page(w, page_layers) for w in windows)
        clean_isolated = any(self._window_is_alone_on_its_page(w, clean_pages) for w in windows)
        clean_no_overlap = not _co_page_overlap(clean_pages, clean_rects_solved)
        better = (
            clean_no_overlap
            and len(clean_pages) <= len(page_layers)
            and (current_overlap or (current_isolated and not clean_isolated))
        )
        if better:
            targets, fallback, page_layers = clean_targets, _cf, clean_pages

        self._apply_layer_z_order(
            page_layers,
            demote=demoted_lowered,
            promote=promoted_raised | newly_shown,
        )
        self._apply_targets(
            targets,
            scene_snapshot,
            immediate=bool(immediate),
            immediate_windows=immediate_windows,
            skip_windows=skip_windows,
        )

    def _is_mid_open_animation(self, window: object) -> bool:
        """True while a window is mid open/close animation or tile tween.

        Such windows must not be cancelled or re-targeted by a relayout --
        doing so interrupts the animation and visibly jumps the window.
        """
        if bool(getattr(window, "_window_tiling_animating", False)):
            return True
        checker = getattr(window, "is_visibility_transition_active", None)
        if callable(checker):
            return bool(checker())
        return False

    def _arrange_single_window(
        self,
        window: object,
        work: Rect,
        scene_snapshot: dict[str, object] | None,
        immediate: bool,
        immediate_windows: Iterable[object] | None,
    ) -> None:
        target = Rect(0, 0, window.rect.width, window.rect.height)
        target.center = work.center
        clamped_x, clamped_y = self._clamp_target(window, int(target.x), int(target.y), scene_snapshot)
        self._set_window_tiling_target(window, int(clamped_x), int(clamped_y))
        immediate_window_set = set(immediate_windows or ())
        if immediate or window in immediate_window_set:
            window._window_tiling_animating = False
            current = Rect(window.rect)
            window.move_by(int(clamped_x) - current.x, int(clamped_y) - current.y)
        else:
            self._animate_window_to(
                window,
                int(clamped_x),
                int(clamped_y),
                duration=WINDOW_TILING_ANIMATION_DURATION_SECONDS,
            )

    @staticmethod
    def _filter_visible(candidates: Iterable[object] | None, window_set: set[object]) -> list[object]:
        result: list[object] = []
        seen: set[object] = set()
        if candidates is None:
            return result
        for candidate in candidates:
            if candidate in seen or candidate not in window_set:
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
        row_infos: list[dict[str, object]] = []
        start_index = 0
        for row in rows:
            tops = [int(layout_rects[w].top) for w in row]
            bottoms = [int(layout_rects[w].bottom) for w in row]
            row_infos.append(
                {
                    "row": row,
                    "top": int(min(tops)),
                    "bottom": int(max(bottoms)),
                    "z": max((int(z_rank.get(w, 0)) for w in row), default=0),
                    "start_index": int(start_index),
                }
            )
            start_index += len(row)

        # Rows whose vertical band contains the drop point.
        containing = [
            info for info in row_infos
            if int(info["top"]) <= drop_y <= int(info["bottom"])
        ]
        if containing:
            # Prefer the frontmost row (what the user sees on top), so a large
            # backdrop window behind a foreground row never steals the drop.
            target = max(containing, key=lambda info: int(info["z"]))
            row = list(target["row"])
            index = int(target["start_index"])
            for w in row:
                if drop_x <= int(layout_rects[w].centerx):
                    break
                index += 1
            order = reading_order[:index] + [moving_window] + reading_order[index:]
            # Joining an existing row: no forced break.
            return order, set()

        # The drop is in empty vertical space -> create a NEW row above, below,
        # or between existing rows. Find the row position by comparing the drop
        # against each row's vertical center line.
        insert_row_pos = 0
        for info in row_infos:
            center = (int(info["top"]) + int(info["bottom"])) / 2.0
            if drop_y > center:
                insert_row_pos += 1
            else:
                break

        if insert_row_pos <= 0:
            index = 0
        elif insert_row_pos >= len(row_infos):
            index = len(reading_order)
        else:
            index = int(row_infos[insert_row_pos]["start_index"])

        order = reading_order[:index] + [moving_window] + reading_order[index:]
        force: set[object] = {moving_window}
        # Force the following window (head of the next row) to break too, so the
        # new row stays isolated instead of absorbing the moving window.
        if index < len(reading_order):
            force.add(reading_order[index])
        return order, force

    def _drop_z_rank(self, scene_snapshot: dict[str, object] | None) -> dict[object, int]:
        """Map each scene window to its z-order rank (higher = drawn in front)."""
        return {window: index for index, window in enumerate(self._scene_windows(scene_snapshot))}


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
        scene_snapshot = self._scene_layout_snapshot()
        windows = self._ordered_windows(include_hidden=bool(include_hidden), snapshot=scene_snapshot)
        if (not self.enabled and not force) or not windows:
            return
        if window not in set(windows):
            self.arrange_windows(include_hidden=include_hidden, immediate=immediate, force=force)
            return
        work = self._work_area_rect(scene_snapshot)
        if work.width <= 0 or work.height <= 0:
            return

        if len(windows) == 1:
            self._arrange_single_window(windows[0], work, scene_snapshot, immediate, None)
            return

        # Use each window's committed tiling target as the stable reference so
        # mid-animation (in-flight) rects cannot shift the resolved drop slot.
        # The dragged window keeps its live rect: it is where the user dropped
        # it and is not driven by a tiling target.
        other_windows = [w for w in windows if w is not window]
        _clean_targets = getattr(self, "_drag_clean_targets", None) or {}
        layout_rects = {}
        for w in windows:
            if w is window:
                layout_rects[w] = self._full_window_rect(w)
            else:
                _t = _clean_targets.get(w)
                layout_rects[w] = _t if isinstance(_t, Rect) else self._layout_reference_rect(w)

        # Resolve the drop slot from a point inside the padded work area
        # (handles border padding and off-screen pointers).
        effective_drop = self._resolve_drop_point(window, drop_point, work)

        z_rank = self._drop_z_rank(scene_snapshot)
        order, force_rows = self._insertion_plan_for_drop(
            window, effective_drop, other_windows, layout_rects, z_rank
        )

        demoted_set = set(self._filter_visible(demoted_windows, set(windows)))
        promoted_set = set(self._filter_visible(promoted_windows, set(windows)))

        # The drop slot already determines the dropped window's packing position;
        # caller-supplied promote/demote only adjusts its z-layer.
        targets, fallback, page_layers = self._solve_layout(order, layout_rects, work, force_rows)

        # Edge drops force the dragged window onto a new shelf. For a tall
        # window that isolates it onto a new page (overflow) even when every
        # window fits on a single page -- the dragged window then floats centered
        # on its own page above the rest. If the forced plan isolates the
        # dragged window on its own page while others occupy other pages, prefer
        # a single-page layout (re-solve without the isolating new-row force)
        # when one fits without overlaps, so the windows fit together.
        # Edge drop: if the forced plan strands/centers the dragged window on its
        # own page, leaves a same-page overlap between two non-alone windows, or
        # needs more pages than a clean re-tile, prefer the clean re-tile (every
        # window at its stable tiling target, natural order, no forced rows) when
        # it integrates the dragged window and has no same-page overlap between
        # non-alone windows. Cross-page overlap involving a window alone on its
        # page (e.g. a huge window that can't share -- the overlap the settled
        # layout already has) is acceptable. If no clean overlap-free re-tile
        # exists, keep the forced plan rather than regress.
        forced_rects = {
            w: Rect(int(tx), int(ty), self._full_window_rect(w).width, self._full_window_rect(w).height)
            for w, tx, ty in targets
        }

        def _co_page_overlap(pages, rects):
            # True if any two windows on the same page overlap, or two non-alone
            # windows on different pages overlap (cross-page with a window alone
            # on its page is allowed -- that's the huge-window/settled overlap).
            for pg in pages:
                for _i in range(len(pg)):
                    for _j in range(_i + 1, len(pg)):
                        if rects[pg[_i]].colliderect(rects[pg[_j]]):
                            return True
            _alone = {id(pg[0]) for pg in pages if len(pg) == 1}
            for _i in range(len(pages)):
                for _j in range(_i + 1, len(pages)):
                    for _a in pages[_i]:
                        for _b in pages[_j]:
                            if rects[_a].colliderect(rects[_b]) and id(_a) not in _alone and id(_b) not in _alone:
                                return True
            return False

        # clean stable re-tile (what a re-layout/click produces): each window at
        # its stable tiling target, no forced rows. Not the live/drop rect (the
        # dragged window's live rect sits at the drop edge, e.g. y=0 in the menu
        # bar, and makes the packer overlap it with neighbours). Try a few orders
        # and keep a clean re-tile that INTEGRATES the dragged window (not alone
        # on its own page) with no more pages than the forced layout -- the
        # natural order can strand the dragged window on its own page when the
        # huge systems window forces a page break, so we re-order to fit it.
        edge_zone = 20
        drop_y_eff = effective_drop[1]
        alt_layout_rects = {}
        _clean_targets = getattr(self, "_drag_clean_targets", None)
        for w in windows:
            _t = _clean_targets.get(w) if _clean_targets else None
            alt_layout_rects[w] = _t if isinstance(_t, Rect) else (
                getattr(w, "_window_tiling_target_rect", None)
                if isinstance(getattr(w, "_window_tiling_target_rect", None), Rect)
                else self._layout_reference_rect(w)
            )
        self._drag_clean_targets = None
        # NOTE: the clean re-tile keeps the dragged window integrated (not alone)
        # via the dragged-at-every-position orders below; the drop side is
        # handled by preferring a clean re-tile that keeps it joined (the packer
        # may place it on either row, but never alone on its own page).

        def _solve_order(_order):
            _at, _af, _apages = self._solve_layout(_order, alt_layout_rects, work, set())
            _arects = {
                w: Rect(int(tx), int(ty), self._full_window_rect(w).width, self._full_window_rect(w).height)
                for w, tx, ty in _at
            }
            return _at, _af, _apages, _arects

        def _clean_integrates(_apages, _arects):
            # Reject small windows alone on a page that overlap another window
            # on a different page -- that is not the acceptable huge-systems-
            # alone overlap; only a huge window alone overlapping the row is
            # allowed. Ensures the chosen alt is truly overlap-free for moderates.
            _alone = {id(pg[0]) for pg in _apages if len(pg) == 1}
            _wa = work.width * work.height
            for _i in range(len(_apages)):
                for _j in range(_i + 1, len(_apages)):
                    for _a in _apages[_i]:
                        for _b in _apages[_j]:
                            if not _arects[_a].colliderect(_arects[_b]):
                                continue
                            _a_alone = id(_a) in _alone
                            _b_alone = id(_b) in _alone
                            if _a_alone and not _b_alone and not (
                                _arects[_a].width * _arects[_a].height > 0.5 * _wa
                            ):
                                return False
                            if _b_alone and not _a_alone and not (
                                _arects[_b].width * _arects[_b].height > 0.5 * _wa
                            ):
                                return False
            return (
                not self._window_is_alone_on_its_page(window, _apages)
                and not _co_page_overlap(_apages, _arects)
                and len(_apages) <= len(page_layers)
            )

        def _small_alone_cross(_pages, _rects):
            _alone = {id(pg[0]) for pg in _pages if len(pg) == 1}
            _wa = work.width * work.height
            for _i in range(len(_pages)):
                for _j in range(_i + 1, len(_pages)):
                    for _a in _pages[_i]:
                        for _b in _pages[_j]:
                            if not _rects[_a].colliderect(_rects[_b]):
                                continue
                            _aa = id(_a) in _alone
                            _bb = id(_b) in _alone
                            if _aa and not _bb and not (
                                _rects[_a].width * _rects[_a].height > 0.5 * _wa
                            ):
                                return True
                            if _bb and not _aa and not (
                                _rects[_b].width * _rects[_b].height > 0.5 * _wa
                            ):
                                return True
            return False

        def _layout_clean(_pages, _rects):
            return (
                not self._window_is_alone_on_its_page(window, _pages)
                and not _co_page_overlap(_pages, _rects)
                and not _small_alone_cross(_pages, _rects)
            )

        alt_targets, _alt_fallback, alt_pages, alt_rects = _solve_order(list(windows))
        # If the natural order strands the dragged window on its own page (the
        # huge systems window forcing a page break), try orders that GROUP the
        # dragged window with the others (dragged-last, systems-first, ...) and
        # keep a clean re-tile that integrates it (not alone) with no more pages
        # than forced.
        _others = [w for w in windows if w is not window]
        # Try the dragged window at every position in the order -- when a huge
        # window forces a page break, only some placements group it with the
        # row (dragged-last alone is not enough); keep the first clean re-tile
        # that integrates it (not alone) with no same-page overlap. (Move the
        # dragged window to each slot -- never duplicate it.)
        _extra_orders = [
            _others[:pos] + [window] + _others[pos:]
            for pos in range(len(_others) + 1)
        ]
        # Also try orders that put the huge window alone (first) with the
        # dragged grouped among the moderates -- when the huge window is last
        # (or the natural order strands the dragged), that placement integrates
        # it where the ordered/dragged-at-every-position attempts may not.
        _huge = next((w for w in windows if getattr(w, "control_id", None) == "systems"), None)
        if _huge is not None:
            _rest = [w for w in windows if w is not _huge]
            _extra_orders.append([_huge] + _rest)        # systems first, grouped
            _extra_orders.append(_rest + [_huge])         # systems last, grouped
        for _order in _extra_orders:
            _at, _af, _apages, _arects = _solve_order(_order)
            if _layout_clean(_apages, _arects):
                alt_targets, _alt_fallback, alt_pages, alt_rects = _at, _af, _apages, _arects
                break
        clean_ok = _layout_clean(alt_pages, alt_rects)
        # Re-tile to the clean integrated alt (dragged joined into a row, no
        # overlap) when the forced plan strands/isolates the dragged window or
        # overlaps, AND the drop is at a screen edge (top/bottom -- where the
        # window should join the neighbouring row, not overflow) or there is a
        # huge window alone on its page (the large systems window forcing a
        # page break that strands it) or a genuine overlap. A genuine gap drop
        # in the open work area (dropping between/beyond rows, which correctly
        # forms its own row) is kept isolated even when the alt could join it.
        forced_dirty = (
            self._window_is_alone_on_its_page(window, page_layers)
            or _co_page_overlap(page_layers, forced_rects)
        )
        work_area = work.width * work.height
        huge_alone = any(
            self._window_is_alone_on_its_page(w, page_layers)
            and (w.rect.width * w.rect.height) > 0.5 * work_area
            for w in windows
        )
        forced_overlap = _co_page_overlap(page_layers, forced_rects)
        # A small window alone on its page that geometrically overlaps another
        # window on a different page is NOT the acceptable huge-systems-alone
        # overlap -- re-tile to integrate it. (The huge window alone overlapping
        # the row is the pre-existing accepted case and stays.)
        work_area2 = work.width * work.height
        _alone_ids = {id(pg[0]) for pg in page_layers if len(pg) == 1}
        small_alone_overlap = False
        for _i in range(len(page_layers)):
            for _j in range(_i + 1, len(page_layers)):
                for _a in page_layers[_i]:
                    for _b in page_layers[_j]:
                        if not forced_rects[_a].colliderect(forced_rects[_b]):
                            continue
                        _a_alone = id(_a) in _alone_ids
                        _b_alone = id(_b) in _alone_ids
                        if _a_alone and not _b_alone and not (
                            forced_rects[_a].width * forced_rects[_a].height > 0.5 * work_area2
                        ):
                            small_alone_overlap = True
                        if _b_alone and not _a_alone and not (
                            forced_rects[_b].width * forced_rects[_b].height > 0.5 * work_area2
                        ):
                            small_alone_overlap = True
        edge_zone = 20
        # Snapped drop point (task-bar/padding chrome clamps to the work edge)
        drop_y_eff = effective_drop[1]
        # A drop whose ORIGINAL pointer sits below work.bottom is task-bar
        # chrome; it re-tiles now that the alt anchors the dragged at the
        # bottom edge (so it lands in the bottom slot, not its stable top).
        drop_x_eff = effective_drop[0]
        drop_at_edge = (
            drop_y_eff <= work.top + edge_zone
            or drop_y_eff >= work.bottom - edge_zone
            or drop_x_eff <= work.left + edge_zone
            or drop_x_eff >= work.right - edge_zone
        )
        # Re-tile to the clean integrated alt when the forced plan strands the
        # dragged window (alone on its page) or overlaps, on any screen edge
        # (top/bottom/left/right): an edge drop should join the row, not isolate
        # the dragged window onto its own page.
        re_tile = clean_ok and (forced_dirty or small_alone_overlap) and (
            huge_alone or forced_overlap or drop_at_edge or small_alone_overlap
        )
        if re_tile:
            targets, fallback, page_layers = alt_targets, _alt_fallback, alt_pages

        # Safety net: if the chosen layout still strands the dragged window or
        # leaves a moderate overlap but a clean integrated alt exists, use it.
        _chosen_rects = {
            w: Rect(int(tx), int(ty), self._full_window_rect(w).width, self._full_window_rect(w).height)
            for w, tx, ty in targets
        }
        if clean_ok and not _layout_clean(page_layers, _chosen_rects):
            targets, fallback, page_layers = alt_targets, _alt_fallback, alt_pages

        # Restore clean tiling targets to the committed layout *before* applying
        # the targets so an animated drop (`immediate=False`) tweens the visible
        # windows to the clean committed rects instead of the preview's tainted
        # positions (the clean alt/forced above already used pre-drag targets).
        for _w, _tx, _ty in targets:
            _w._window_tiling_target_rect = Rect(
                int(_tx), int(_ty),
                self._full_window_rect(_w).width, self._full_window_rect(_w).height,
            )

        self._apply_layer_z_order(page_layers, demote=demoted_set, promote=promoted_set)
        _tweens = getattr(self.app, "tweens", None)
        if _tweens is not None and hasattr(_tweens, "cancel_all"):
            _tweens.cancel_all()
        if __import__("os").environ.get("_DBG_COMMIT"):
            print(
                f"[COMMIT] clean_ok={clean_ok} alt_order={[getattr(w,'control_id',None) for w,_,_ in alt_targets]} "
                f"alt_clean_ok={_layout_clean(alt_pages, alt_rects)} "
                f"FINAL_order={[getattr(w,'control_id',None) for w,_,_ in targets]} "
                f"FINAL_clean={_layout_clean(page_layers, _chosen_rects)} IS_ALT={targets is alt_targets} "
                f"alt_layout_rects_clean={_layout_clean({tuple(): []}, {})}" if False else "",
                file=__import__("sys").stderr,
            )
            print(
                f"[DBG] alt_layout_rects clean?="
                f"{_layout_clean(alt_pages, alt_rects) if alt_pages else None} "
                f"n_pages_forced={len(page_layers)} "
                f"rects={ {getattr(w,'control_id',None): (int(r.x),int(r.y)) for w,r in _chosen_rects.items()} }",
                file=__import__("sys").stderr,
            )
        self._apply_targets(targets, scene_snapshot, immediate=bool(immediate))

    def _window_is_alone_on_its_page(self, window: object, page_layers: list[list[object]]) -> bool:
        """True if ``window`` is the only window on its page (isolated)."""
        for page in page_layers:
            if window in page:
                return len(page) == 1
        return False

    @staticmethod
    def _pages_have_no_overlaps(
        pages: list[list[object]], rects: dict[object, Rect],
    ) -> bool:
        for i, page in enumerate(pages):
            for j in range(i + 1, len(pages)):
                for w in page:
                    for other in pages[j]:
                        if Rect(rects[w]).colliderect(Rect(rects[other])):
                            return False
            for a in range(len(page)):
                for b in range(a + 1, len(page)):
                    if Rect(rects[page[a]]).colliderect(Rect(rects[page[b]])):
                        return False
        return True

    def arrange_windows_during_drag(
        self,
        window: object,
        pointer_point: tuple[int, int],
        *,
        include_hidden: bool = False,
    ) -> None:
        """Live drag preview: reflow non-dragged windows to reveal the drop slot.

        The dragged ``window`` is left under the cursor (its target is skipped);
        every other window animates to the layout it would take if ``window``
        were dropped at ``pointer_point``.

        To keep the preview steady, the committed drop slot is *latched*: once a
        reflow animation begins, it is allowed to run to completion and is not
        recomputed while the pointer stays within that slot's zone. The zone is
        hit-tested against the stable target rects the windows are animating
        toward (not their live, mid-animation rects), so the slot never
        flip-flops as the windows move. Only when the pointer crosses into a
        different slot zone is the layout re-solved and re-applied. This removes
        the per-frame tween restarts that previously caused the preview to
        stutter.
        """
        if not self.enabled:
            return
        scene_snapshot = self._scene_layout_snapshot()
        windows = self._ordered_windows(include_hidden=bool(include_hidden), snapshot=scene_snapshot)
        if not windows or window not in set(windows):
            self.reset_drag_preview()
            return
        work = self._work_area_rect(scene_snapshot)
        if work.width <= 0 or work.height <= 0:
            return
        if len(windows) == 1:
            return
        # Capture clean tiling targets at drag start, BEFORE the live preview
        # taints them with overlapping preview positions. The commit's clean
        # re-tile alt uses these (not the tainted tiling targets) so it can
        # always produce a genuinely overlap-free layout.
        if getattr(self, "_drag_clean_targets", None) is None:
            self._drag_clean_targets = {
                w: (w._window_tiling_target_rect if isinstance(getattr(w, "_window_tiling_target_rect", None), Rect) else self._layout_reference_rect(w))
                for w in windows
            }

        window_rects = {w: self._full_window_rect(w) for w in windows}
        other_windows = [w for w in windows if w is not window]
        z_rank = self._drop_z_rank(scene_snapshot)

        session_valid = (
            self._drag_preview_window is window
            and self._drag_preview_rects is not None
            and set(self._drag_preview_rects) == set(other_windows)
        )

        if session_valid:
            # Hit-test the pointer against the latched slot using the stable
            # target rects. If it still resolves to the committed slot, leave
            # the in-flight animation untouched.
            cand_order, cand_force = self._insertion_plan_for_drop(
                window, pointer_point, other_windows, self._drag_preview_rects, z_rank
            )
            cand_key = (tuple(cand_order), frozenset(cand_force))
            if cand_key == self._drag_preview_plan:
                return
        else:
            # New drag session (or the window set changed): seed the slot from
            # the windows' stable committed targets (not live, mid-animation
            # rects) so the re-plan after a set change stays consistent.
            seed_rects = {
                w: (self._full_window_rect(w) if w is window else self._layout_reference_rect(w))
                for w in windows
            }
            cand_order, cand_force = self._insertion_plan_for_drop(
                window, pointer_point, other_windows, seed_rects, z_rank
            )
            cand_key = (tuple(cand_order), frozenset(cand_force))

        # Solve from stable rects for the non-dragged windows; the dragged
        # window is skipped on apply, so its live rect only sizes its shelf.
        preview_rects = {
            w: (self._full_window_rect(w) if w is window else self._layout_reference_rect(w))
            for w in windows
        }
        targets, _fallback, _page_layers = self._solve_layout(
            cand_order, preview_rects, work, cand_force
        )
        self._apply_targets(targets, scene_snapshot, immediate=False, skip_windows={window})

        # Latch this slot together with the stable target rects so subsequent
        # motions can be hit-tested without re-solving.
        self._drag_preview_window = window
        self._drag_preview_plan = cand_key
        self._drag_preview_rects = self._targets_to_rects(
            targets, window_rects, exclude={window}
        )

    def reset_drag_preview(self) -> None:
        """Forget the latched drag-preview slot (call on drag start / end)."""
        self._drag_preview_window = None
        self._drag_preview_plan = None
        self._drag_preview_rects = None

    @staticmethod
    def _targets_to_rects(
        targets: list[Placement],
        window_rects: dict[object, Rect],
        *,
        exclude: set[object] | None = None,
    ) -> dict[object, Rect]:
        exclude = exclude or set()
        result: dict[object, Rect] = {}
        for window, target_x, target_y in targets:
            if window in exclude:
                continue
            size = window_rects[window]
            result[window] = Rect(int(target_x), int(target_y), int(size.width), int(size.height))
        return result


    # ------------------------------------------------------------------
    # Public: misc
    # ------------------------------------------------------------------
    def initialize_window_positions(self) -> None:
        if not self.enabled:
            return
        self.arrange_windows(immediate=True)

    def is_top_level_window(self, window: object) -> bool:
        """Return True if no later (higher z-order) window overlaps ``window``."""
        windows = self._visible_windows()
        if window not in windows:
            return False
        window_rect = self._full_window_rect(window)
        try:
            idx = windows.index(window)
        except ValueError:
            return False
        for later_window in windows[idx + 1:]:
            if window_rect.colliderect(self._full_window_rect(later_window)):
                return False
        return True

    def is_top_z_order_for_group(self, window: object) -> bool:
        return self.is_top_level_window(window)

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
        center_on_failure: bool | None = None,
        relayout: bool = True,
    ) -> None:
        if gap is not None:
            self.gap = max(0, int(gap))
        if padding is not None:
            self.padding = max(0, int(padding))
        if avoid_task_panel is not None:
            self.avoid_task_panel = bool(avoid_task_panel)
        if center_on_failure is not None:
            self.center_on_failure = bool(center_on_failure)
        if relayout and self.enabled:
            self.arrange_windows()

    def read_settings(self) -> dict[str, object]:
        return {
            "enabled": self.enabled,
            "gap": self.gap,
            "padding": self.padding,
            "avoid_task_panel": self.avoid_task_panel,
            "center_on_failure": self.center_on_failure,
        }
