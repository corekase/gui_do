"""Window tiling drag mixin for WindowLayoutHandler: border-contact drop
classification, drag-session state and drop-hint latching.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import Rect

from .window_layout_models import DropIndicator

if TYPE_CHECKING:
    from collections.abc import Iterable

    from ..app.gui_application import GuiApplication
    from ..controls.chrome.window_control import WindowControl
    from .window_layout_models import _SceneSnapshot


class _WindowLayoutDragMixin:
    """Drop classification, drag session and drop-hint latching
    (mixin for WindowLayoutHandler)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # WindowLayoutHandler owns the runtime attributes.
        app: GuiApplication
        enabled: bool
        gap: int
        row_gap_hit_pad: int
        row_join_minimum_hit_height: int
        row_drop_indicator_height: int
        row_edge_release_margin: int
        zoom_to_fit: bool
        min_zoom: float
        focused_window: WindowControl | None
        auto_drain_enabled: bool
        _row_rows: list[list[WindowControl]] | None
        _drag_preview_window: WindowControl | None
        _drag_preview_plan: tuple | None
        _drag_preview_rects: dict[WindowControl, Rect] | None
        _drag_preview_rows: list[list[WindowControl]] | None
        _drag_drop_indicator: DropIndicator | None
        _drag_drop_gap_zone: tuple[int, int] | None
        _drag_edge_latch: str | None
        _drag_lateral_edge: str | None
        _drag_session_rects: dict[WindowControl, Rect] | None
        _drag_session_zooms: dict[WindowControl, float] | None

        def _chrome(self, metric: int) -> int: ...

        def _natural_size(self, window: WindowControl) -> tuple[int, int]: ...

        def _natural_rect(self, window: WindowControl) -> Rect: ...

        def _layout_reference_rect(self, window: WindowControl) -> Rect: ...

        def _work_area_rect(self, snapshot: _SceneSnapshot | None = None) -> Rect: ...

        def _scene_snapshot(self) -> _SceneSnapshot: ...

        def _ordered_windows(
            self, include_hidden: bool, snapshot: _SceneSnapshot | None = None
        ) -> list[WindowControl]: ...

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
        ) -> None: ...

        def _animate_dragged_zoom_at_grab(
            self, window: WindowControl, target_zoom: float, *, duration: float = 0.14
        ) -> None: ...

        def row_plan(
            self,
            window: WindowControl,
            drop_point: tuple[int, int],
            *,
            new_row: str | None = None,
            recency: dict[WindowControl, int] | None = None,
            commit: bool = False,
        ) -> tuple[
            dict[WindowControl, Rect], dict[WindowControl, float], list[WindowControl], Rect
        ] | None: ...

        def _commit_geometry(
            self,
            rects: dict[WindowControl, Rect],
            zooms: dict[WindowControl, float],
            snapshot: _SceneSnapshot | None,
            *,
            immediate: bool = False,
            immediate_windows: Iterable[WindowControl] | None = None,
        ) -> None: ...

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
        plan: tuple[
            dict[WindowControl, Rect], dict[WindowControl, float], list[WindowControl], Rect
        ] | None = None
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
