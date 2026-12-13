# Subplan 09 — Single ordering policy (layout order == z-order)

## Why

The tiler has accumulated interacting rules: a z-order preserved separately from geometry, a
"packing order", pins for lowered windows, page-break heuristics for drops, isolation rules, and a
cross-page overlap guard. Each was introduced to patch an interaction between *two different
orderings*: the geometric order and the stacking order.

The durable fix is to have **one ordering**: the layout order *is* the z-order.

## Hard constraint (measured, not assumed)

The demo's full window set cannot fit one screen without layering:

```
systems 1536x889 + gap + life 620x681   ...  row heights 889 + 16 + 681 = 1586 > work height 1014
```

A window keeps its size, so a non-overlapping grid cannot show all four windows at once. Pages must
remain as the **overflow presentation** — but pages become a *derived consequence of the single
order* instead of a parallel concept.

## The model

1. **One order.** `windows` = visible scene nodes in scene order (BFS). This is simultaneously the
   packing order, the page-formation order and the z-order. Nothing else orders windows.
2. **Rows.** Greedy shelf packing by width: a window joins the current row when
   `row_width + gap + width <= work.width`; otherwise a new row. Row height = tallest member; rows
   stack with `gap`; each row centered horizontally.
3. **Pages.** A row that would exceed the remaining work height starts a new page. Each page is
   centered vertically; pages are drawn in order (page 0 = back). Page membership is therefore a
   contiguous band of the order — a page can never mix z-positions.
4. **Z-order is written from the layout.** Every committed solve re-orders the scene to the flattened
   page order, then applies explicit `demote` (to the front of the order = back layer) and `promote`
   (to the end = front layer).
5. **Operations are order operations.**
   - `lower(window)`: move the window to the **front** of the order (page 0, back layer) and re-tile.
   - `raise(window)`: move it to the **end** (front layer) and re-tile.
   - `drop(window, point)`: compute the spatial slot against the rows of the other windows and
     **splice** the window into the order there; the dragged window is not additionally promoted
     beyond that splice.
   - visibility: hide removes the window from the order by visibility; show appends at its scene
     position and promotes it (newly visible = front).

## What this deletes

| Rule | Status |
|---|---|
| separate `_packing_order` | already deleted (follow-up 7) |
| `_pinned_back` / `_pin_first` | **delete** — "lowered" is order position, not pin state |
| drop `page_break` heuristics (`force_page_before` use in the handler) | **delete** — a spliced window lands where the order puts it; pages follow |
| cross-page overlap guard in drop acceptance | **delete** — pages never overlap within a page; cross-page layering is the overflow design |
| `keep_isolation` / `_first_isolating_clean` / `_was_isolated_on_its_page` | **delete** — a window's page follows its order position; there is no "stranded" state to police |
| `_stranded_windows` in the clean preference | **delete** — same reason |

`force_page_before` stays in the pure packer (it is a legitimate solver capability) but the handler no
longer needs it; remove it from the handler wrappers to avoid dead parameters.

## Acceptance / verification

- Full suite green after updating tests that pinned the removed rules.
- The ordering invariant is testable and added as a regression:
  **for every commit, `scene order == flatten(pages)` after promote/demote is applied**; a page never
  contains windows that are non-contiguous in the pre-solve order.
- Demo sequences re-run: open/lower/raise, drag to each side, lower→drag→raise, double drop, hide/show.

## Risks

| Risk | Mitigation |
|---|---|
| Lowering a window into the back page can put it behind a backdrop, so a "raise" is needed to see it | That is the consistent meaning of "send to back"; the raise restores it (test). |
| Dropping a window onto a page that is full puts it on the next page (front) rather than overlapping | Consistent with the single order; no overlap is ever produced. |
| Tests pinned to pins/page-breaks must change | They encode the rules being removed; update them to assert the ordering invariant instead. |

## Execution log — completed

**Result:** full suite **4,802 tests OK**; contract subset OK; `ruff` clean; intent audit clean.
Handler 1,297 → **1,202 lines**.

### Removed (rules that policed the old dual ordering)

| Construct | Why it could go |
|---|---|
| `_pinned_back`, `_pin_first` (and the pin bookkeeping in `arrange_windows`, `move_window_to_back`, the drop) | "Lowered" is a position in the single order: the app moves the window to the front of the scene, the layout packs it first, and the flatten writes that same order back to z |
| `force_page_before` (pure solver + handler wrappers) and the drop's page-break heuristics | A spliced window lands where the single order puts it; pages follow from row overflow, never from a side rule |
| `keep_isolation`, `_first_isolating_clean`, `_was_isolated_on_its_page`, `_stranded_windows` | There is no "stranded" state to police — a window's page is simply its order position |
| the cross-page overlap guard in drop acceptance | A page never overlaps itself, and cross-page layering is the overflow design |
| pinned/isolated early-return in the drag preview | Nothing to skip |

### Kept deliberately (drop policy, not a page hack)

Edge drops (top/bottom of the work area) still join the neighbouring row when the forced row break
would strand the dragged window on its own page, and a canonical order that groups it is preferred.
This is a user-facing drop rule; it never touches ordering state.

### Verification

- Ordering invariant holds after every commit: `scene order == flatten(pages)` plus explicit
  promote/demote; pages are contiguous bands of the single order.
- Demo sequences re-checked: open/lower/raise (raise restores the original layout), lower + drag of a
  higher window (lowered window stays on the back page), repeated drop at the same point (idempotent),
  spatial drops left/right/top/bottom (order differs per side as expected), hide/show.

