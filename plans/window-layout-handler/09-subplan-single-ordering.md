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

## Follow-up: drop ordering root cause (fixed)

`_insertion_plan_for_drop` had **two** return paths. The empty-space branch was spliced into the
existing order, but the *containing-row* branch (dropping onto a row) still returned the spatial
**reading order**, which re-sorted every peer. Dropping a window therefore re-layered a lowered window
(mandelbrot) back to the front. Both branches now splice the dragged window into the *existing* order
at the resolved anchor; peers keep their relative z. Verified: lower mandelbrot → drag the non-menu
window again → `z [mandelbrot, systems, life, non_menu]` is unchanged (mandelbrot stays behind), and
the clean-candidate list was reduced to orders that only move the dragged window (the area-sorted
orders that could re-layer peers were removed).

## Executed: option (a) — single non-overlapping row grid

**Model:** one grid of rows per work area. Rows wrap by width and stack with `gap`; there are **no
pages** and rows never overlap. When the grid is taller than the work area it is **top-aligned** and
the overflow is reported (`WindowLayoutHandler.last_overflow`, pixels); the app can scroll or
zoom-to-fit instead of the layout silently layering windows.

**Changes:**
- `pack_pages` no longer starts a page on height overflow (rows only); `position_pages` top-aligns an
  overflowing grid. `Layout.overflow` and `handler.last_overflow` report the excess.
- `_last_solve_layers` is one page (the grid) — page membership can no longer be non-contiguous in z.
- `_apply_placements` applies solved targets verbatim (`clamp=False`); clamping an overflowing row
  would push it on top of the rows above. Only the centred single-window fallback still clamps.
- Drop hit-testing: a containing row must also contain the drop point **horizontally**; inserting at a
  row's left edge starts that row (forced shelf break at the dragged window), so "drop left of systems"
  lands immediately left of it. Both insertion-plan branches splice the dragged window into the
  *existing* order at the anchor, so a drop never re-layers peers.
- Removed: page breaks, edge-isolation/pin logic and their helpers.

**Verified:** full suite **4,801 tests OK**; ruff clean.

```
open all four      one grid, top-aligned, life/mandel below the fold, overflow > 0, no overlaps
lower mandelbrot   mandelbrot first in the grid and in z, no overlaps
raise mandelbrot   original grid restored
lower → drag peer  lowered window stays behind (z unchanged), no overlaps
drop non-menu left of systems (mandel lowered)   non_menu x=103, y=729 — left of systems, no overlaps
```

**Idempotence (implemented):** a repeated identical drag is a no-op. Two guarantees, both pinned:
`_drop_on_own_slot` (raw pointer inside the window's committed slot) restores the drag session
without solving, and a drop whose solved placements already match the live positions refreshes
`_window_tiling_target_rect` but applies no placement, so no tween is cancelled or restarted
(`_placements_are_current`). Verified in the demo: two identical titlebar drags to the same screen
point produce byte-identical pages/rects with nothing animating. Note that dropping at the same
*absolute* point while the window sits elsewhere is a genuinely different gesture (e.g. a point above
every row requests a new top row), so it legitimately produces a different — still non-overlapping —
grid. Tests: `tests/test_window_layout_nudge_and_lower.py::TestDropIdempotence`.

**Reported:** with mandelbrot lowered, the non-menu window could not be dropped to the left of the
systems window.

**Diagnosis (two parts):**
1. *Independent bug (fixed):* the containing-row test used the vertical band only, then picked the
   frontmost row. A point left of a centred foreground row (but inside the backdrop's span) resolved
   into the foreground row and inserted there, so the window never landed left of `systems`. Rows must
   also contain the drop point horizontally; among spanning rows the frontmost wins. Verified: with no
   window lowered, dropping at the systems left edge now yields `non_menu x=103` immediately left of
   `systems` (no overlap).
2. *Model limit (the open design question):* with `mandelbrot` lowered, the lowered window owns the
   back page and that page still has free height. The dropped window is spliced immediately before
   `systems` in the order, so the packer fills the back page's free shelf instead of joining
   `systems`' page — it cannot be both behind (order) and on `systems`' page (geometry). Forcing a page
   break at the drop would restore "left of systems" but re-introduces the overlap / "doesn't move"
   symptoms in other configurations. This is exactly the (a) single grid with off-screen overflow vs
   (b) layered pages choice; it needs the answer before further rules are added.


With content taller than the work area (889 + 16 + 681 > 1014), the model must choose between:
(a) one page with rows overflowing off-screen (no overlap, some windows invisible), or
(b) layered pages (all visible, pages overlap by design).

Within (b), a drop onto the page behind a page-filling window can land on a lower shelf of that page
and geometrically overlap a window on another page; forbidding it makes the drop fall back to another
page (the window "doesn't go where dropped"). Both outcomes have been reported as errors at different
times, so no page-break/pin rule can satisfy both. A true non-overlapping spatial grid requires (a) or
window resizing, which the module contract forbids.


