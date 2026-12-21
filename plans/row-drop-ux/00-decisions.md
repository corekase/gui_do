# Decision log — row-drop-ux

Append-only. Every decided question gets an entry with the decision, the rationale, and what it
constrains. Revisit only by appending a new entry (never edit history).

## D-1 (item 1): the min-1 empty row is state-only — no visible placeholder strip

**Decision:** when the window set is empty, `_row_rows` is normalized to `[[]]` (one empty row);
nothing is drawn for it (an empty row has no members, so the engine produces no rects anyway).
**Rationale:** the user's rule is about row *management* ("minimum number of rows is 1 and that
row may be empty"), not about painting an empty strip. A visible placeholder would be new chrome
nobody asked for. **Constraint:** if the user later wants an empty-row placeholder visual, that is
a follow-up, not part of this plan.

## D-2 (item 1): the handler owns the invariant, the pure engine keeps its contract

**Decision:** `row_layout.py`'s `_clean` keeps dropping empty rows (its contract, pinned by
`tests/test_row_layout.py`); `WindowLayoutHandler` normalizes `[[]]` at its own write points
(`arrange_windows` empty-window path, `row_state_for` seeding, `row_layout` write-back).
**Rationale:** the engine is pure geometry (no scene knowledge); "the desktop always has at least
one row" is desktop state policy.

## D-3 (item 2): edge classification reads the window's DRAWN borders vs the work-area borders

**Decision:** replace the mixed model (pointer-aim pad for top/bottom + `_drag_blocked_edges`
clamp-refusal signal for left/right) with one positional rule per edge, measured on the dragged
window's `display_rect` against the tiler's work-area rect, tolerance `pad = max(gap, 28)`:

- drawn left  ≤ work.left  + pad → insert at the FRONT of the aimed row.
- drawn right ≥ work.right - pad → insert at the END of the aimed row.
- drawn top   ≤ work.top   + pad → new row at the BEGINNING, window placed in it.
- drawn bottom ≥ work.bottom - pad → forced new row at the END.

The clamp keeps the window inside the bounds, so "on the left of the work area's side" is read as
"at (within pad of) the work area's side". Aim (logical pointer) still decides *which row* the
horizontal edges splice into (nearest band when the window is pushed sideways) and the within-row
order. Explicit `new_row="top"/"bottom"` actions bypass classification (unchanged).
**Rationale:** the user framed all four rules as window-border-vs-work-area-border; one basis for
all four edges, and it is inherently per-motion (the latched blocked-set reversal bug class
disappears). The blocked-edge geometric validation in `row_plan` becomes redundant (clamp refusal
implies border contact) and is removed from classification.

## D-4 (item 2): top/bbottom carry an ARRIVAL gate; left/right do not

**Decision:** a top/bottom edge rule fires only when the window **arrived** at that edge during
this drag: the live border is at the edge AND the session-start border was not (compare
`_drag_session_rects` + `_drag_session_zooms` against the live `display_rect`). With no drag
session (direct programmatic drop), edge contact counts as arrived. Left/right fire on contact
alone.
**Rationale:** the top row rests flush against the work-area top by construction (and the bottom
row can rest flush when the stack fills the area). A pure positional rule would turn every nudge
inside a flush row into "open a new row" — the exact defect class the lifecycle skill measured
("gate the exemption on having ARRIVED at an edge during this drag, never on merely BEING at an
edge"). Left/right cannot produce that absurdity: a row strip is centred, so side contact means
the window was pushed to the work-area side, and "already at the end + nudge" resolves as a
fixed point (insert at the end it already occupies).

## D-5 (item 2): horizontal edges outrank vertical edges when both contact

**Decision:** when the drawn box contacts left/right AND top/bottom simultaneously (corner), the
horizontal reading wins (splice into the nearest row's end); the vertical row-opening is skipped.
**Rationale:** preserves the current precedence (a blocked horizontal drag is a reordering gesture
and "must never open a row"), and a corner is genuinely ambiguous — reorder is the safer reading.
Tall windows contacting top+bottom at once resolve to the nearer vertical edge.

## D-6 (item 3): the indicator is latched by the tiler and drawn by the panel, under the windows

**Decision:** `WindowLayoutHandler` latches a `DropIndicator` (dataclass: `rect: Rect`,
`kind: "slot" | "row"`) during `arrange_windows_during_drag`, derived from the same preview plan
the drop commits (parity rule: the indicator can never disagree with the landing). Public read:
`drag_drop_indicator()`. Cleared in `reset_drag_preview` (runs at drag end, before the commit).
`PanelControl.draw_window_phase` draws it first (under all windows) while a drag session is live:
translucent fill + dashed outline in `theme.highlight`, mirroring `FocusVisualizer`'s dashed-rect
pattern with a panel-local helper (no cross-tier import, no churn in focus_visualizer).
**Rationale:** the tiler owns the placement math (fixes belong in the control layer); the panel
owns the desktop draw loop and already receives `app` in the window phase. Drawing under windows
is correct because the preview moves peers live — the target area is empty space by the time the
indicator shows.

## D-7 (item 3): indicator geometry per kind

**Decision:**
- `kind="slot"` (join/reorder within a row): the dragged window's landing slot — plan rect at the
  plan zoom, as a drawn rect (natural size × zoom, top-left anchored).
- `kind="row"` (new row at top/bottom, or a gap insert): a full work-area-width strip at the new
  row's band top with the new row's drawn height.
**Rationale:** a slot ghost answers "where will I land" for joins; a strip answers "a new row
opens here" for row-creating drops. Both come from the plan, so preview parity holds.

## D-8 (item 4): seam hit zone = gap + `row_gap_hit_pad` per side; indicator draws the hit zone

**Decision:** the between-rows hit zone is `[upper_band_bottom - row_gap_hit_pad,
lower_band_top + row_gap_hit_pad]` with a new named handler attribute `row_gap_hit_pad` default
**40** (replaces the hard-coded `gap_hit = max(gap, 28)`). The item-3 indicator for a gap aim
draws exactly this zone (full work-area width), so the visible hint is the hit area — what you
see is what you hit.
**Rationale:** the user asked for the between-rows area to be "a bit padded in the vertical to
make it easier to hit". Current zone is 72 px tall with gap=16 (28 px eaten into each band);
40 px/side gives 112 px with the same shape. The pad is a named attribute so it is tunable
without touching classification code.

## D-9 (item 4): seam resolution is a pair of rows with explicit anchor-side handling

**Decision:** the gap branch resolves the seam to (upper band, lower band); the anchor member is
taken from the upper band when possible, else from the lower band, and the post-removal insertion
index is computed from the anchor's side: anchor from upper → insert AFTER the upper row's index;
anchor from lower → insert AT the lower row's index. The current code only handles the upper-anchor
case (`position + 1` guarded by `anchor in upper members`) and silently falls through to a JOIN
when the upper band holds only the dragged window — a gap aim there must open a row at the seam,
not join the lower row.
**Rationale:** the lifecycle skill's "an insert seam is a pair of rows, not an ordinal index"
rule; the fall-through is the measured defect this item fixes.

## D-10 (follow-up): boundary new rows compress the whole arrangement — they never join away

**Decision:** in `_local_row_geometry`, when a new row cannot fit at `min_zoom`, the entry's
position decides the fallback. A boundary row (entry index `0` or the last entry — what a
top/bottom edge gesture opens) compresses the whole arrangement by one uniform factor and takes
exactly the remaining vertical space, so the requested end row opens holding the dragged window
alone and the restack fits by construction. An interior row (gap insert) keeps the nearest-row
join + drain + `entry.drop = True`. Edge classification (D-3 drawn borders vs the work area) and
the arrival gate (D-4) are unchanged — only the fit below the floor changed.
**Rationale:** measured defect (reproduced with `~/.hermes/cache/scratch/probe_edge_row.py`): a
top/bottom edge drop in a crowded work area merged into a peer row, so the row count could never
exceed the window count and the requested end row never opened. Centre-based aiming was considered
and rejected: edge hits stay on the drawn border (D-3) and the aim stays the logical pointer
(LAY-033) — the defect was in the fallback, not the classification. The compression mirrors the
canonical solve's uniform vertical shrink (`row_layout.py::layout_rows`); the remainder rule (the
new row takes exactly `work.height - gap_total - sum(other heights)`) absorbs per-row rounding
drift — measured 1 px overshoot (1081 > 1080 budget) before it — so the restack fits by
construction.
**Constraint:** intent claims re-pointed in the same change: LAY-060 (cap statement only), new
LAY-061 (boundary compression) and LAY-062 (interior join), reason recorded in
`docs/intent/layout.md` section 7. Pinned by `tests/test_window_edge_row_compression.py` (bottom
drop opens at the end, top drop opens at the beginning, flush nudge still joins). The min-1/max-rows
invariants (D-1, item 1) and the join semantics (LAY-059) are unchanged.