"""Window tiling row mixin for WindowLayoutHandler: row structure repair,
committed row geometry, row-local drag plans and the canonical row solve.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from pygame import Rect

from .row_layout import _oldest, layout_rows, row_scale
from .window_layout_models import _DragRow, _LocalRowEntry

if TYPE_CHECKING:
    from collections.abc import Iterable

    from ..controls.chrome.window_control import WindowControl
    from .window_layout_models import _SceneSnapshot


class _WindowLayoutRowsMixin:
    """Row structure, committed geometry and row-local drag plans
    (mixin for WindowLayoutHandler)."""

    if TYPE_CHECKING:
        # Handler state this mixin reads — declared for the type checker;
        # WindowLayoutHandler owns the runtime attributes.
        _row_rows: list[list[WindowControl]] | None
        _drag_session_rects: dict[WindowControl, Rect] | None
        _drag_session_zooms: dict[WindowControl, float] | None
        _drag_preview_rows: list[list[WindowControl]] | None
        _drag_drop_gap_zone: tuple[int, int] | None
        _drag_lateral_edge: str | None
        min_zoom: float
        drop_min_zoom: float
        gap: int

        def _chrome(self, metric: int) -> int: ...

        def _scene_snapshot(self) -> _SceneSnapshot: ...

        def _ordered_windows(
            self, include_hidden: bool, snapshot: _SceneSnapshot | None = None
        ) -> list[WindowControl]: ...

        def _work_area_rect(self, snapshot: _SceneSnapshot | None = None) -> Rect: ...

        def _natural_size(self, window: WindowControl) -> tuple[int, int]: ...

        def _layout_reference_rect(self, window: WindowControl) -> Rect: ...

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

        def _border_edge_intent(
            self, window: WindowControl, drawn: Rect, work: Rect, aim: tuple[int, int], pad: int
        ) -> str | None: ...

        def _apply_edge_intent_hysteresis(
            self, drawn: Rect, work: Rect, pad: int, raw_intent: str | None
        ) -> str | None: ...

        def _seam_hit_extension(self, band_height: int) -> int: ...

        def _aim_names_a_band_or_seam(
            self, aim_y: int, bands_before: list[tuple[int, int, list[WindowControl]]]
        ) -> bool: ...

        def _aim_within_edge_pad(self, aim_y: int, edge: str, work: Rect, pad: int) -> bool: ...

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
    ) -> tuple[
        dict[WindowControl, Rect],
        dict[WindowControl, float],
        list[list[WindowControl]],
        list[WindowControl],
    ]:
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
    ) -> tuple[
        dict[WindowControl, Rect],
        dict[WindowControl, float],
        list[list[WindowControl]],
        list[WindowControl],
    ]:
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
    ] | None:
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
