# Slot drop rewrite — implementation plan

The drop path is a lifecycle, not a placement function. Seven attempts to swap one function inside
`arrange_windows_for_drop` each failed on a different subset of the same policies, because those
policies read the packing solver's own output. This plan moves the whole lifecycle into one module,
built against the primitives that already exist and are tested, with the pinned tests as its spec.

## What exists and is trusted

| Module | Piece | Tests |
| --- | --- | --- |
| `gui_do/layout/window_grid.py` | `GridSlot`, `derive_slots`, `assign_slot`, `target_slot`, `drop_row_insert`, `insert_row`, `expand_grid`, `fit_slots`, `fit_rects`, `slot_rects`, `fit_zoom` | `tests/test_window_grid.py` (22) |
| `gui_do/layout/spatial_relations.py` | `relation_order`, `intent_rect` | `tests/test_spatial_layout_solver.py` (8) |
| `tests/test_spatial_layout_sequence.py` | the reported drag sequence | 1 |

None of these needs to change for the rewrite; they are the vocabulary.

## New module: `gui_do/layout/slot_drop.py`

```python
@dataclass(frozen=True, slots=True)
class DropIntent:
    """Where the pointer says the dragged window goes, and what that means structurally."""
    kind: Literal["noop", "edge", "gap", "interior"]
    slot: GridSlot | None        # target chunk; None for noop and gap (gap carries row)
    row: int | None              # opened row for a gap drop
    edge: Literal["top", "bottom", "left", "right"] | None


@dataclass(frozen=True, slots=True)
class SlotFit:
    slots: dict[object, GridSlot]
    rects: dict[object, Rect]
    zooms: dict[object, float]
    factor: int                  # resolution ladder step that produced the fit


def resolve_intent(*, dragged, point, rects, work, gap, pin_first_row=False) -> DropIntent
    # noop    : the pointer is inside the dragged window's own chunk (own-slot policy)
    # edge    : top/bottom/left/right clamped slot (edge policy; drain floor not consulted here)
    # gap     : drop_row_insert opened a row -> row index, no slot yet
    # interior: target_slot -> (row, col)

def fit_intent(*, intent, slots, rects, sizes, columns, dragged, factors=(1,2,4,8)) -> SlotFit | None
    # gap  -> GridSlot(row=intent.row, col=0) then fit_slots
    # else -> fit_slots(intent.slot) then fit_rects(moved=dragged)

def verdict(handler, fit, *, drained_ok) -> bool
    # the ONLY place that asks the packing solver: acceptable? needs a page? must drain?
    # a fit whose peer zoom is below min_zoom goes to the drain policy, which re-runs
    # resolve_intent/fit_intent on the surviving set.

def commit(handler, fit, *, promote, demote, immediate) -> None
    # geometry only: _apply_layer_z_order + _apply_placements(rects, zooms); no bookkeeping.
```

`SlotDrop.run(...)` is the lifecycle: `resolve_intent → fit_intent → (drain, then retry) → verdict →
commit`, returning `True` when it committed (so the caller returns) and `False` when the caller must
fall back to the legacy path (only while the migration is in progress).

## Policy map (each row is a test that already exists)

| Behaviour | New location | Pinning test |
| --- | --- | --- |
| A drop on its own chunk changes nothing | `resolve_intent` → `noop` | `test_drop_on_own_slot_*`, `…no_op_*` |
| Top/bottom edge clamps to first/last row; left/right to first/last column | `resolve_intent` → `edge` | `test_pointer_over_task_bar_snaps_to_bottom`, `test_top_menu_bar_drop.*` |
| A gap drop opens an **isolated** row | `resolve_intent` → `gap`; `fit_intent` places at that row | `test_drop_between_rows_in_gap_is_isolated`, `…gap_close_to_row1`, `…gap_drop_isolates…`, `…gap_below_row_with_horizontal_room…` |
| Overflow drains the same way for every entry | `verdict` → drain policy, then retry | `test_drop_overflow_uses_the_same_drain_lifecycle`, `test_interior_drop_does_not_drain_scaled_peers`, `test_top_edge_drop_prefers_smaller_peer_zoom_over_drain` |
| Every edge drop leaves the set solved | `fit_intent` + `verdict` | `test_each_edge_drop_leaves_every_window_solved` (4 edges) |
| Untouched windows keep their rects | `fit_rects` (already) | `test_drop_uses_stable_rects_for_non_dragged_windows` — **rewrite** to assert on `_drop_rects`, the shared input |
| The reported drag sequence settles `[mandel, non_menu, life]` | the whole lifecycle | `test_spatial_layout_sequence` |

## Migration steps (each is a gate)

1. **Land the module + pure tests.** `resolve_intent` and `fit_intent` are pure; `verdict`/`commit`
   take the handler. Ship with `SlotDrop.run` unreferenced. Gate: new pure tests green, suite green.
   **Done** — 9 pure tests in `tests/test_slot_drop.py`.
2. **Wire `noop` and `interior`.** These are the cases already proven by the current code; the
   legacy path still handles edges, gaps and drain. Gate: full suite green *and* the sequence test.
   **Done** — interior drops commit the fit as geometry (`_commit_fit`), gated to pointers inside the
   arrangement's bounding box so edge and gap drops keep their legacy policy. Suite green (5087).
3. **Move `gap`.** `resolve_intent` returns `gap`; `fit_intent` places the isolated row. Gate: the four
   gap tests green; no change to edge tests.
   **Done.** Isolated-row geometry lives in `fit_rects(..., isolated_row=row)` (full-width band at
   `prev_bottom + gap`, rows above untouched, rows below shifted only by the part of the band the gap
   could not absorb) and `fit_intent` threads the handler's gap into it. Three fixes were needed and
   each is recorded: the band offset, the partial shift, and passing `gap` through.
4. **Move `edge`.** All four edges, including the task-bar equivalence. Gate: the edge and top-menu
   tests green.
   **Not started.** Edge drops still resolve through the legacy splice; `resolve_intent` classifies them
   (after gaps, never before: an edge band must not pre-empt a gap row) but the handler only fits
   `interior` and `gap`.
5. **Safety net (landed early).** `fit_intent` validates every fit: a fit whose rects collide or leave
   the work area returns `None`, so the caller keeps the drain-aware legacy path. This is what made the
   nudge/no-overlap test and the drag sequence pass together — a wrong fit can never be committed.
6. **Move `verdict`/drain.** The drain policy becomes the only place the solver is consulted. Gate: the
   three drain tests green.
6. **Retire the legacy plan for drops.** `_insertion_plan_for_drop` keeps only the `pin_first_row`
   (top-snap) use; every other caller is gone. Gate: suite green, ruff delta zero, demo headless.

## Risks and how they are caught

- **Bookkeeping fabrication** (measured before): `commit` touches geometry only — a test asserting a
  later solve still behaves will catch any reintroduction.
- **Re-gridding the arrangement**: `fit_rects` preserves untouched rects byte for byte; the stable-rects
  test is the guard once rewritten to the shared input.
- **Edge/drain interaction**: the drain policy lives in `verdict`, not in the resolutions, so an edge
  drop can shrink peers first and drain only at the floor (`test_top_edge_drop_prefers_smaller_peer_zoom_over_drain`).
- **Two writers**: `SlotDrop.run` returning `True` is the commit; the caller must not re-solve
  afterwards. The sequence test and the stabilise-ids test catch a double write.

## Non-goals

- Visibility reflows (open/close) keep the slot-ordered `arrange_windows` path landed earlier.
- Zoom policy, pages, and transitions are read through `verdict`, not reimplemented.
