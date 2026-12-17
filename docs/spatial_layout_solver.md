# Spatial layout solver — replacement plan

The tiling solver grew by accretion: placement order comes from the z-order, drop insertion
re-derives rows from bands, and several fallbacks (`_first_acceptable_clean`, the focused
"standard" solve, the drag preview) can replace the plan that was just computed. The result is a
solver whose output depends on which branch ran, not on where the windows are — so dragging a third
window reorders two untouched ones.

This plan replaces the **decision** half of the solver with one spatial-aware module, and makes the
**commit** half single-writer. The geometry primitives it delegates to (`shelf_packing.solve`,
`solve_focus`) and the presentation path (placements, zoom, transitions, pages) stay.

## Contract

1. **Placement follows spatial relations.** For every pair of windows, the solve preserves the
   dominant current relation: clearly above, clearly left, or — for overlapping rects — the dominant
   direction of their centres. Relations that cannot all hold in a linear packing are broken by a
   deterministic tie-break (current packing index, then `control_id`).
2. **Z-order is draw order only.** Raising a window must never reorder placement.
3. **Drop intent overrides relations for the dragged window only.** Its intent rect is its current
   rect moved so the drop point is its centre, which makes an edge touch (top/bottom/left/right) a
   move in that direction. The other windows keep their relations.
4. **One writer per solve.** A drop applies the layout it solved; the drag preview must not commit
   placements that make the final drop a no-op. Fallbacks must receive the same ordered window list.
5. **Edge touch is intent.** A dragged window whose edge reaches a work-area edge counts as a move
   towards that edge, for all four edges.

## Stages

| # | Stage | Artifact | Gate |
| --- | --- | --- | --- |
| 0 | Acceptance tests first | `tests/test_spatial_layout_solver.py` (pure) + `tests/test_spatial_layout_sequence.py` (real app, the reported sequence) | tests exist and fail on the current solver |
| 1 | Relation order module | `gui_do/layout/spatial_relations.py`: `relation_order`, `intent_rect` | pure unit tests green |
| 2 | Route every solve through it | `window_layout_handler`: `arrange_windows`, `arrange_windows_for_drop`, drag preview, fallbacks | sequence test green |
| 3 | Single-writer commit | drop applies its own solve; preview cannot defeat it | sequence + suite green |
| 4 | Retire the old ordering helpers | `_row_preserving_plan`'s row reading order where the relation order supersedes it | suite + audit green |

## Acceptance

- The reported sequence settles `[mandel, non_menu, life]` left-to-right: `mandel` stays left of
  `life` after both drags, and `non_menu` lands between them when dropped in the centre.
- `zoom ∈ {1.0, 0.5, 0.35}` irrelevant — the solver works in design space, scaled draws only project.
- Full suite green on pygame-ce and pygame; intent audit passes; ruff delta zero.

## Non-goals

- Replacing `shelf_packing`'s zoom/overflow maths or the presentation transitions.
- Changing task-bar/menu/palette behaviour (they call the same solve).
- Page/workspace semantics beyond "pages derive from the packing order".

## Grid slots (row/column with spans)

The ordering approaches above (z-order, row bands, a relation graph) all re-derive a window's
position on every solve, which is why an untouched window could move. `gui_do/layout/window_grid.py`
makes position *state*:

- `GridSlot(row, col, row_span, col_span)` — a window owns a cell, optionally spanning cells, so the
  relations are structural: a smaller column is left of a larger one, a smaller row is above.
- `derive_slots(rects)` — the slots that describe the arrangement already on screen (rows from the
  rect tops, columns from the x order inside a row). Rebuilding rects from these cannot swap two
  windows that are not already swapped.
- `assign_slot(slots, window, slot, columns=…)` — a drag gives the dragged window a new slot; any
  window under the new span is displaced to the vacated cell or the first free one.
- `slot_rects(slots, sizes, work, gap)` — rects plus a uniform zoom; a spanning window is as wide as
  its span, and the whole grid is centred in the work area.
- `grid_shape(count)` — as-square-as-possible rows/columns for an equal-cell grid.

Integrated so far: `arrange_windows` builds the visibility-reflow order and row breaks from the
committed layout's slots (`_slot_order_and_forces`), so a reflow packs the arrangement the user has
rather than a derivation of the z-order.

Still open: closing a *peer* still reorders the surviving pair when the top-snap pin owns the first
row — the pinned branch orders the rest from slots, but the close path's own re-solve wins afterwards.
The next step is to make the close commit slot placement directly (apply `slot_rects` output) instead
of going through the packing solver's candidate comparison.

## Port checklist for the slot drop

Every attempt to flip the drop path over fails on the same nine tests. Classified by what they
actually assert — this is the port list, and only the first row is a test that should change:

| Test | Asserts | Action |
| --- | --- | --- |
| `test_drop_uses_stable_rects_for_non_dragged_windows` | that `_insertion_plan_for_drop` receives the committed rects | **rewrite**: the contract is "non-dragged windows are packed from committed state"; assert it on `_drop_rects`, which both paths share |
| `test_drop_between_rows_in_gap_is_isolated`, `…gap_close_to_row1`, `…gap_drop_isolates…` | behaviour: a gap drop owns its own row between the neighbours | keep — implement in the slot commit (row order + isolation) |
| `test_pointer_over_task_bar_snaps_to_bottom` | behaviour: an edge drop equals a drop just inside the edge | keep — the target already matches; the committed geometry must too |
| `test_each_edge_drop_leaves_every_window_solved (left)` | behaviour: a left-edge drop leaves a valid, non-overlapping solution | keep |
| `test_relations_survive_the_sequence` | behaviour: the drag sequence settles `[mandel, non_menu, life]` | keep |
| `test_drop_overflow_uses_the_same_drain_lifecycle`, `test_interior_drop_does_not_drain_scaled_peers` | behaviour: overflow uses the drain lifecycle; an interior drop does not drain peers | keep |

**The blocker these share:** the slot commit's idea of "this fits" is *uniform zoom only*, while the
solver's is *focus zoom + pages + drain*. A grid that fits at `min_zoom` uniformly can still be a set
the lifecycle would have drained, and vice versa. Before the drop path can commit slots directly, the
fit test must be shared: ask the solver (`_solve` on the slot order) whether the set is acceptable,
drain if it is not, and only then commit the slot rects for the accepted set.

### What the three-step attempt proved (and two real bugs it fixed)

Wiring "slot target → solver verdict → slot commit" left the failures unchanged, and instrumenting the
branch map (spying on `_drop_on_own_slot`, `_drop_at_edge`, `_drain_for_drop`,
`_insertion_plan_for_drop`) showed the drops reach the plan, so the target/verdict/commit split is not
the missing piece. Two genuine defects were found and remain worth keeping:

1. **A gap drop retargeted a neighbour.** `drop_row_insert` opens a row, but `target_slot` re-derives
   rows from rects and cannot see the empty row, so it targeted the neighbour. Fixed by letting the
   opened row be the target (`GridSlot(row=opened_row, col=0)`) instead of re-deriving it.
- **Fabricated solver bookkeeping corrupted later solves.** Setting `current_workspace`,
   `last_workspace_count`, `_workspace_of` and each window's `_window_workspace` from a page-less grid
   put the tiler in a state other tests read. A slot commit must touch geometry only.

**The real blocker (measured after those fixes):** `slot_rects` **re-grids the whole layout** — uniform
cells, uniform zoom — so every existing window's rect changes. Every positional assertion in the drop
tests fails because of that, not because of the target or the order. The grid must *coordinate*
placement, not re-layout it:

- untouched windows keep their rects **byte for byte**;
- the moved window's rect is carved out of the target cell (split the neighbour row/column, or open the
  new row's band) exactly as the splice does;
- zoom changes only for the windows that must shrink to fit.

That is a carve-out placement algorithm over the slot structure — `slot_rects` as written is the wrong
primitive for a drop and should stay a *fixture/grid* helper.

### Update: carve-out exists, the drop port still stops at columns

`fit_rects` now *is* the carve-out primitive (untouched rects preserved, per-window zoom, cell widths
from single-cell chunks, moved window excluded from the cell metrics), and it is wired for **column
drops inside a row**: `arrange_windows_for_drop` sends an interior drop through
`target_slot → fit_slots → fit_rects` and commits the rects without any further solve. The reported
drag sequence settles `[mandel, non_menu, life]` and the suite is green with that path live.

Row-to-row remains on the legacy splice, and two attempts to move it over have been reverted:

1. **Gap via intent only** — eight failures. The row was opened but not *isolated*: the packing
   re-flowed the neighbours' heights around it.
2. **Gap with explicit isolated-row geometry** (`fit_rects(..., isolated_row=row)`: full-width band at
   the dragged window's natural height, rows above unchanged, rows below shifted) — the same eight
   failures. So isolation is not only geometry: the gap policy also depends on the solver's page/shelf
   decisions and on the work-area width, which the grid does not model.

**Conclusion for the next attempt:** either model pages/shelves in the grid (a row band that can spill
to a new page), or keep gap and edge drops permanently on the splice path and confine the chunk model
to intra-row placement — which is exactly the behaviour the user reports working ("dragging windows
along columns in a row now works fairly reliably").

## Status

- **Stage 1 — done.** `gui_do/layout/spatial_relations.py` (`relation_order`, `intent_rect`), tested by
  `tests/test_spatial_layout_solver.py`.
- **Stage 2 — done for drops inside a single row band.** `_insertion_plan_for_drop` orders the
  non-dragged windows by their committed relations and inserts the dragged window where its intent
  centre falls; a work-area side edge counts as first/last in the row. Drops between rows, and drops
  whose pointer straddles several bands (a backdrop enveloping a foreground row), keep the row and
  z-order machinery — that is what the existing edge and gap tests pin.
- **Stage 3 — verified by test.** `tests/test_spatial_layout_sequence.py` drives the reported
  sequence; without the change it fails with "the untouched windows swapped: mandel must stay left of
  life", with it the sequence settles `[mandel, non_menu, life]`.
- **Stage 4 — open, with the blocker measured.** Closing a *peer* (not the pinned main) still swaps two
  untouched windows: the close reflow solves `preferred` (row-preserving) vs `clean` (canonical) and
  `_prefer_clean` can pick the canonical packing, which is derived from the z-ordered list. Three
  variants were tried and reverted:
  1. ordering only the preserved windows by relation — no effect, `clean` still won;
  2. ordering the rest of the set around the pinned main — no effect, same reason;
  3. ordering the whole solve input — fixes the pair but breaks the focus-layout expectations pinned by
     `test_window_layout_focus_zoom` (rows-vs-columns preference, focused-column stability,
     idempotent clean pack).

  The next step is therefore to migrate the *focus layout* branch (`solve_focus` /
  `_is_focus_layout` / `_prefer_clean`) to the same relation order at the same time as the list, so
  the canonical candidate is itself relation-consistent instead of being re-derived from z-order.
