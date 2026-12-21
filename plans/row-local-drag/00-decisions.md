# Decisions

## Questions for the user

| # | Question | Options | Recommendation |
| --- | --- | --- | --- |
| Q1 | When a drag opens a **new row** but the remaining stack leaves too little vertical space, what should the new row do? | (a) Cap the new row's height to the available space, floor at `min_zoom`; below the floor the preview falls back to joining the nearest row. (b) Open the row at natural size and let the stack overflow, reporting `last_overflow` (no app consumer exists today — `MANUAL.md` documents it as a diagnostic only). | **(a) chosen by user 2026-12-20.** Cap-to-fit with floor; below the floor the preview falls back to joining the nearest row. Keeps the no-overlap / in-work-area invariant (S-I5) true during drag. Drain-at-commit for genuine overflow unchanged. |

All other decisions below carry recommendations and need no answer before stage 1 starts; Q1 only
gates stage 2's new-row branch.

## Decisions

### D-1 — Committed geometry is derived, not stored

Drag reactions need each row's committed band (top, height) and scale. Derive them at drag start
from `_drag_session_rects` / `_drag_session_zooms` (already captured by `_ensure_drag_session`), or
from committed target rects for direct `row_drop` calls without a session. **No new persistent
per-row geometry state** — it cannot go stale against `_row_rows`, and the derivation is a pure
function unit-testable in stage 1.

### D-2 — Vertical reaction is position-only

Rows below an inserted/removed band shift vertically by the band delta (plus/minus gap); their
scales never change during drag. Scales change only for the destination row (join) and the new row
(create). This is the user-facing "only that row reacts" rule; it is the core of BC-1.

### D-3 — New-row height policy (⚠ Q1)

Cap to available vertical space, floor `min_zoom`; below floor, preview falls back to joining the
nearest row (the gesture never silently creates an overflowing row). Commit-time drain (LAY-034) is
unchanged. Alternative (b) recorded above.

### D-4 — Canonical solve stays global

`arrange_windows`, open/close and visibility reflow keep calling `layout_rows` with the uniform
vertical shrink (LAY-019). Drag locality does **not** extend there. Interaction check: `row_scale`
is a deterministic function of membership and work width, so committed scales after a local drop
equal what a global solve would compute for the same membership, absent overflow — the next
visibility event therefore does not visibly rescale everything. Cap-to-fit (D-3) keeps the drag
path from ever producing an overflowing committed stack, so the divergence case does not arise.

### D-5 — Migration flag, excised on flip

`WindowLayoutHandler.local_row_drag = False` gates the local reaction. Stages 2–3 land behind it
(default behaviour unchanged, suite green). Stage 4 flips the default after migrating the families,
then deletes the old global-reaction drag path and the flag in the same pass. The flag is a
migration instrument, never a coexistence end state.

### D-6 — Eviction previews live

When the destination row's post-join scale would fall below `min_zoom`, the preview shows the
post-eviction structure (oldest member out, per recency) so preview and commit agree (S-I4 parity,
LAY-034). Drain at commit stays via `app.close_window_for_layout_drain`.

### D-7 — Bootstrap falls back to the canonical solve

`row_drop` called on a scene with no committed geometry yet (fresh scene, tests seeding
`_row_rows` directly) runs the canonical `layout_rows` solve once to establish geometry, then reacts
locally. `test_top_menu_bar_drop.py` and `test_border_padding_drop.py` (drop on a fresh scene) are
the gates for this path.

### D-8 — Source row keeps its committed scale when a member leaves (stage 2)

The spec's join row was silent on a non-empty source row. Decision: the source row keeps its
committed scale (remaining members are **not** re-fitted during or after the drag); its band
height is recomputed as the tallest remaining member at that scale, and rows below shift by the
delta. Rationale: the user's rule is "only the destination row reacts" — a membership change on
the source side must not grow the remaining members. Known consequence: the committed scale of a
width-constrained source row then differs from `row_scale(remaining)`, so the next canonical
solve (open/close) re-fits it — recorded against D-4's no-divergence property.

### D-9 — Gap insertion shifts rows below by `h + gap` (stage 2)

The engine stacks rows contiguously (`row_top += row_height + gap`, `row_layout.py:128`), so a
new band inserted between two rows pushes the row below down by the full `h + gap`; the existing
16 px gap absorbs nothing measurable. Pinned by `test_a_gap_aim_opens_a_row_and_shifts_rows_below`.
(The lifecycle skill's "gap absorbs slack" arithmetic applies to non-contiguous committed
spacing; the local restack normalizes to contiguous stacking.)

### D-10 — Pointer-only drop coordinate (user directive, 2026-12-20)

The logical mouse position is the sole drop coordinate: `row_plan` aims by the release point, the
window's body centre is never consulted, and the dead `collidepoint` fallback at HEAD was excised.
This supersedes the plan spec's body-centre fallback edge case (`01-specification.md:118`) and
LAY-033's body-based language. The degenerate no-pointer call (`arrange_windows_for_drop`/
`row_drop` without a point) stands in the window's natural centre. The D-3 nearest-row fallback
distance also measures from the drop coordinate (plumbed through `_plan_geometry`/
`_local_row_geometry`), never the window body. Chrome/padding drop tests re-derived to the
pointer rule; the 9 suite failures sorted into removed-rule premises (8) and a stale fixture aim
(1) — no code regression.

### D-11 — The latched preview survives the release reset (stage 5)

`reset_drag_preview` ran between drag-end and drop-commit and cleared `_drag_preview_plan`, so
the commit found rows but no plan and re-planned over preview-moved geometry -- the drop then
disagreed with the gesture (the Stage 5 gesture probe reported 23 problems: source-row rescale
violating S-I3/D-8, band shifts violating S-I1, overflow violating S-I5). Shipped semantics:
the release reset forgets the session and preview diagnostics only; the latch (rows + plan)
survives until `_commit_row_drop_local` consumes it; the next gesture's press clears leftovers
(a gesture that ended without a drop), and the hidden/invalid-window early return in
`arrange_windows_during_drag` clears rows + plan fully. Verified: gesture probe PASS (4
gestures, previewed == committed == expected), suite 4959 OK. LAY-030 amended accordingly;
the plan's "reset_drag_preview unchanged" notes (`04-subplan-3-commit.md`,
`06-subplan-5-docs-closeout.md`) aligned to the shipped semantics.

### D-12 — The vertical budget applies to joins too (post-stage bug fix)

Reported defect (2026-12-20): dragging windows between rows grew them toward full size
without scaling back down, eventually running off the bottom of the screen. Mechanism: D-3's
cap-to-fit covered only NEW rows. A join re-scaled the destination row to its pure width fit
(`row_scale`), discarding the canonical solve's uniform vertical shrink, and the local restack
never checked total stack height against `work.height`. On a canonically shrunk stack each
join un-shrunk the destination row toward full size, shifted rows below past the work-area
bottom, and pure drags never re-applied the shrink. Repro (`scale_drift_repro.py`, outside the
repo): four 600x600 windows on rows `[[a,b],[c,d]]` (canonical factor 0.86); joining `a` into
row 1 jumped the destination zoom 0.86 -> 1.0 and the stack bottom 1064 -> 1148, 84px past
`work.bottom`. Shipped semantics: after the local re-solve, a grown row (members a strict
superset of the committed band -- a join destination or a D-3 fallback target) is capped to
the vertical budget `available = work.bottom - anchor - gaps - sum(other heights)`; when the
cap scale falls below the width scale the band height recomputes at the cap scale. Untouched
rows keep their committed bands byte-for-byte (S-I1/LAY-057), the source keeps D-8, and the
stack fits by construction. No eviction floor: vertical fit is absolute, mirroring the
canonical uniform shrink (LAY-019), which carries no floor either. Verified: repro probe
clean; differential proof (disabling the cap fails all three regression tests on destination
zoom 1.0 > committed scale; restoring turns them green); suite 4962 OK; gesture probe still
PASS. LAY-059 amended (join cap clause); regression module
`tests/test_window_layout_vertical_budget.py`.

## Declared behaviour changes

These retire current behaviour deliberately; they are not cruft to be cleaned silently.

| # | Change | Replaces | Pinned by |
| --- | --- | --- | --- |
| BC-1 | Drag preview no longer rescales windows outside the affected row(s) | `row_plan`/`layout_rows` re-solve of all rows per pointer motion | `test_window_layout_nudge_and_lower.py` (nudge idempotence survives, far-drag re-derived), new locality tests |
| BC-2 | Rows are added/removed live during drag | Structure changes only at drop-commit time | `test_row_layout_adapter.py` structure assertions re-derived; new live-row tests |
| BC-3 | Edge drop opens a row by shifting rows below down, instead of rescaling the whole stack | LAY-019 uniform shrink applied during drag | `test_window_edge_drop.py` geometry re-derived; LAY-019 amended in stage 5 |
| BC-4 | Drop classification aims by the logical mouse position only | body-based classification (HEAD `row_plan` aim = drawn body centre) + dead `collidepoint` fallback | re-derived `test_border_padding_drop.py` / `test_top_menu_bar_drop.py`; LAY-033 amended |

## Observations (pre-existing gaps — out of scope, recorded only)

- `_record_focus` is never defined: `window_layout_handler.py:1358` does
  `getattr(self, "_record_focus", None)` → always `None`; `_focus_history` is never written and
  `recency` is not threaded through the drop path (eviction falls back to `row[0]`).
- `arrange_windows_for_drop` accepts `promoted_windows`, `demoted_windows`, `pin_first_row` and
  ignores all three (tests pass `promoted_windows=` today). Kept for signature stability; not fixed
  in this plan.
- The module docstring still describes the retired uniform-zoom/workspace model (contradicts the
  row engine and LAY-035). Distilled in stage 5, not before.
