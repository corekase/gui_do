"""Window tiling planning mixin for WindowLayoutHandler: scene traversal,
window discovery, container ordering, placement application, arrange paths.
"""
from __future__ import annotations

import contextlib
from collections import deque
from typing import TYPE_CHECKING

from pygame import Rect

from .window_layout_models import WINDOW_TILING_ANIMATION_DURATION_SECONDS, _SceneSnapshot

if TYPE_CHECKING:
    from collections.abc import Iterable

    from ..app.gui_application import GuiApplication
    from ..app.scene import Scene
    from ..controls.chrome.window_control import WindowControl


class _WindowLayoutPlanningMixin:
    """Scene traversal, window discovery and placement application
    (mixin for WindowLayoutHandler)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # WindowLayoutHandler owns the runtime attributes.
        app: GuiApplication
        scene: Scene | None
        enabled: bool
        focused_window: WindowControl | None
        _row_rows: list[list[WindowControl]] | None
        _recently_shown: set[WindowControl]
        _drag_session_rects: dict[WindowControl, Rect] | None
        min_zoom: float
        drop_min_zoom: float
        animation_stagger_seconds: float
        animation_stagger_max_seconds: float

        def _work_area_rect(self, snapshot: _SceneSnapshot | None = None) -> Rect: ...

        def _full_window_rect(self, window: WindowControl) -> Rect: ...

        def _set_window_tiling_target(
            self, window: WindowControl, target_x: int, target_y: int
        ) -> None: ...

        def _clamp_target(
            self,
            window: WindowControl,
            target_x: int,
            target_y: int,
            snapshot: _SceneSnapshot | None = None,
        ) -> tuple[int, int]: ...

        def _set_window_zoom(self, window: WindowControl, zoom: float) -> None: ...

        def _apply_placement_now(
            self, window: WindowControl, target_x: int, target_y: int
        ) -> None: ...

        def _remaining_animation_seconds(self, window: WindowControl) -> float | None: ...

        def _animate_window_scale_and_move(
            self,
            window: WindowControl,
            target_x: int,
            target_y: int,
            target_zoom: float,
            *,
            duration: float,
            warm_at: float = 0.75,
        ) -> None: ...

        def _animate_window_to(
            self, window: WindowControl, target_x: int, target_y: int, *, duration: float
        ) -> None: ...

        def _cancel_window_motion(self, window: WindowControl) -> None: ...

        def commit_row_layout(
            self,
            windows: list[WindowControl],
            work: Rect,
            snapshot: _SceneSnapshot | None = None,
            *,
            immediate: bool = False,
            immediate_windows: Iterable[WindowControl] | None = None,
            recency: dict[WindowControl, int] | None = None,
        ) -> list[WindowControl]: ...

        def row_drop(
            self,
            window: WindowControl,
            drop_point: tuple[int, int] | None = None,
            *,
            recency: dict[WindowControl, int] | None = None,
            immediate: bool = True,
            new_row: str | None = None,
        ) -> list[WindowControl]: ...

        def _natural_rect(self, window: WindowControl) -> Rect: ...

        def _layout_reference_rect(self, window: WindowControl) -> Rect: ...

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

    def _ordered_windows(
        self, include_hidden: bool, snapshot: _SceneSnapshot | None = None
    ) -> list[WindowControl]:
        """Layout members in scene (z) order — the layout order *is* the z-order.

        Pages are overflow layers derived from this single order, so a page holds
        a contiguous band of the stack and later pages draw in front.
        """
        windows = (
            list(snapshot.windows)
            if snapshot is not None
            else list(self._scene_snapshot().windows)
        )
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

    def _drop_rects(
        self, windows: list[WindowControl], dragged: WindowControl
    ) -> dict[WindowControl, Rect]:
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
