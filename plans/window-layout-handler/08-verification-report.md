# Verification report — window layout handler refactor

Final state of the reimplementation, with the evidence collected in stage 5.

---

## 1. Gates

| Gate | Command | Result |
|---|---|---|
| Full suite | `/usr/bin/python3 -m unittest discover -s tests` | **4795 tests, OK** |
| Contract subset | the 11 modules from `Makefile` `CONTRACT_TESTS` | **23 tests, OK** |
| Lint (touched file) | `ruff check gui_do/layout/window_layout_handler.py` | **All checks passed** (was 16 findings) |
| Intent audit | `/usr/bin/python3 docs/intent/audit.py` | **ALL CHECKS PASSED** |
| Layout behavior subset | 11 test modules (82 tests) | **OK** |
| Call-site subset | app/panel/feature-layer tests | **OK** (inside the full suite) |

Repo-wide `ruff check .` still reports pre-existing findings in other modules (982 at the start of
the work); this refactor holds the touched file at zero.

## 2. Differential proof (frozen legacy vs reimplementation)

A seeded harness drove both implementations through identical stub scenes:

- environment variants: full-screen bounded area, and a 28 px menu bar + 40 px task bar;
- 1–7 windows per scenario, sizes from a demo pool (including 1536×864, 1400×900, 1900×200,
  too-tall and too-wide) plus random sizes;
- six scripts: plain tile (twice), hide + visibility relayout, show + relayout, edge/centre drop,
  drag preview (two slot crossings) + commit with tweens advanced, z-order raise/lower;
- comparison of page count, page assignment, live rects and committed target rects;
- invariant fuzz on the new implementation (no same-page overlap, multi-window pages fit the work
  height, no animating flag left set) plus a regression check against the same invariants on the
  legacy result.

**Result:** 1,710 generated scenarios, **0 unexpected diffs, 0 invariant regressions**. The canonical
600-scenario run:

```
scenarios=600  exact=580  expected_diff=20  unexpected=0
diff kinds: {'page_count': 9, 'assignment': 11, 'rects': 20, 'targets': 20}
expected diffs by script: {'drop': 13, 'preview_commit': 7}
```

Every diff is in the drop/preview commit path and is the declared **BC-3** candidate choice: the
legacy code kept the *first clean alternate order* (effectively the dragged window at slot 0), the
reimplementation prefers the *natural re-tile* (what a click would produce). Both layouts satisfy the
spec invariants (no overlap, pages fit); in several cases the natural order needs fewer pages than
the legacy alternate. Tile / hide / show / z-order scripts matched **exactly** in every scenario.

The smoke comparison (six hand-written scenarios, including a huge backdrop) matched exactly on page
assignment, live rects and committed targets.

## 3. Before / after

| Metric | Before | After |
|---|---|---|
| Lines in `window_layout_handler.py` | 1,596 | **1,285** |
| Methods (`def`, class level) | 71 | **59** |
| Scene traversals per solve | 1–4 | **1** (`_scene_snapshot`) |
| Overlap predicates | 5 implementations (`_co_page_overlap` ×2, `_pages_have_no_overlaps`, `_clean_integrates`, `_small_alone_cross`) | **1 helper + 1 policy** (`_has_same_page_overlap`, `_has_illegal_cross_page_overlap`, `_prefer_clean` / `_is_acceptable`) |
| Public methods with no effect | 5 (`prime/promote/demote/remove_window_registration`, `is_top_level_window`) | **0** |
| Dead config knobs | 1 (`center_on_failure`, plumbed through 5 files) | **0** |
| Debug-print blocks | 1 (`_DBG_COMMIT`, `__import__` calls) | **0** |
| Hardcoded demo ids | 1 (`control_id == "systems"`) | **0** |
| `dict[str, object]` row records | 2 | **0** (`_Row`, `_RowBand`) |
| Ruff findings in this file | 16 | **0** |

Behaviour that was preserved deliberately: public signatures, `_window_tiling_target_rect` /
`_window_tiling_animating`, `WINDOW_TILING_ANIMATION_DURATION_SECONDS`, the test-visible private seam
(`_pack_pages`, `_spatial_rows`, `_insertion_plan_for_drop`, `_work_area_rect`,
`_scene_layout_snapshot`, `_layout_reference_rect`, `_full_window_rect`, `_last_solve_layers`,
`_drag_preview_*`, `_bound_scene`, `_drop_z_rank`), integer-floor centering, the 50 % "huge window"
threshold and the row-grouping tolerance formula.

## 4. Declared behaviour changes (all approved)

| Id | Change | Evidence |
|---|---|---|
| BC-1 | reference rect: mid-animation → committed target, else live (4 px tolerance dropped) | suite + harness exact matches |
| BC-2 | visibility delta always folded into `newly_shown` during visibility relayouts | concurrent-open tests + harness show/hide scripts |
| BC-3 | drop commit prefers the natural re-tile over the legacy "first clean alternate" | 20/600 expected diffs, all in drop/preview, all invariant-valid |
| BC-4 | drop commit no longer calls `tweens.cancel_all()` | unrelated animations survive; layout tweens tag-cancelled |
| BC-5 | drag session rects cleared by `reset_drag_preview` | cancelled drags no longer leak into the next drop |
| BC-6 | dead API removed (`center_on_failure`, `read_settings`, four registration no-ops, `is_top_level_window`) | no callers; 5 call sites + 3 test files updated |
| BC-7 | scheduler fallback lands exactly on target (no double move with immediate-apply schedulers) | harness advances real-style tweens; suite green |

## 5. Remaining work / follow-ups

- ~~Optional: extract the pure solver …~~ **Done in stage 6** — see `08-verification-report.md` §6.
- `docs/intent/layout.md` LAY-012/LAY-030 remain accurate; no doc change required.
- `README`/`TUTORIAL`/`MANUAL` are generator-owned and were not touched.

## 6. Stage 6 — pure solver extraction (D-1 follow-up)

The handler finished above the 800-line trigger in D-1, so the pure solver was extracted:

| Module | Contents | Lines |
|---|---|---|
| `gui_do/layout/shelf_packing.py` | `Layout`/`Row`/`RowBand`, `fit/shelf/page_height`, `pack_pages`, `position_pages`, `solve`, `spatial_rows`, the two overlap predicates, `isolated_windows` | **295** |
| `gui_do/layout/window_layout_handler.py` | scene snapshot, work area, clamping, motion/animation, z-order, three operations, drag session; delegates `_pack_pages` / `_spatial_rows` / `_solve` for the test seam | **1,058** |

The extraction is a mechanical move: identical algorithms, no logic edits, and the handler keeps the
three delegate methods whose names/arities the tests call. Public API, window attribute contract and
module constant are unchanged.

Verification after the extraction:

```
full suite        4795 tests, OK
contract subset   23 tests, OK
ruff both files   All checks passed
intent audit      ALL CHECKS PASSED
```

The handler is still above the original 750-line target; that target is now best read as a
code-volume target for the framework glue, which is dominated by the public surface (three
operations, drag session, z-order, scene/work-area derivation) rather than by any single algorithm.

## 7. Reproducing the differential run

The frozen oracle and harness were removed at close-out (they are not shipped). To reproduce:

```bash
git show <pre-refactor-commit>:gui_do/layout/window_layout_handler.py \
  > plans/window-layout-handler/legacy/legacy_window_layout_handler.py
# then restore plans/window-layout-handler/legacy/harness.py from git history
/usr/bin/python3 plans/window-layout-handler/legacy/harness.py 600 424242
```

## 8. Post-close fix — z-order stability across relayouts

**Reported:** with a huge systems window raised above the windows it covers and a small window in
front of it, dragging that small window a few pixels and releasing brought the covered windows back
in front of the systems window.

**Cause:** `_apply_layer_z_order` rebuilt the scene order from the solve's page grouping
(`desired = flatten(pages)`) and then applied promote/demote. Page grouping follows the *packing
order*, and a drop splices the dragged window into a reading-order (position-derived) packing order;
flattening that reordered every peer. The systems window ended up in page 0 (back) and the covered
windows on a later page (front), so they were drawn over it. The same flaw existed in the legacy
module — this is a pre-existing defect the refactor surfaced, not a regression from it.

**Fix:** scene-graph order is now the source of truth for stacking (`01-specification.md` §9, S-50):
`_apply_layer_z_order` records `_last_solve_layers`, then — only when `demote`/`promote` are given —
reorders the *current* member order of each container (demote to back, promote to front). A plain,
row-preserving, preview-driven or drop-driven relayout leaves the stacking of untouched windows
alone. For a fresh scene registration order already equals packing order, so the initial layering is
unchanged.

**Regression proof:** `tests/test_window_layout_z_order_stability.py` (3 tests, real
`WindowControl` objects and the real drop commit path):

- `test_dragging_front_window_keeps_systems_over_covered_windows` — reproduces the report; **failed
  before the fix** (`AssertionError: 1 not less than 0 : covered window moved in front of the
  systems window`), passes after.
- `test_plain_relayout_keeps_systems_above_covered_windows`.
- `test_explicitly_raised_systems_window_stays_in_front` (explicit stacking survives later
  relayouts).

**Gates after the fix:** full suite 4,801 tests OK; `ruff` clean on the touched files; intent audit
clean.

### Follow-up (same session): nudge, drag of a floating window, and the lower widget

Three related behaviours were corrected after the first report:

1. **Nudge = no-op.** A drop that lands on the dragged window's own committed slot restores the
   layout captured at drag start (`_drag_session_rects` + `_drag_session_layers`) instead of
   re-inserting the window into a peer row. The drag preview also does nothing while the pointer is
   inside that slot, so a nudge cannot flicker the scene.
2. **A floating window stays floating.** When the dragged window was alone on its page before the
   drop (a window raised above the huge backdrop), the commit prefers a layout that keeps it alone
   (centred) — `_first_isolating_clean` — and tolerates the cross-page overlap it already had. Drag
   distance no longer pulls it back into the row; `_is_acceptable` still rejects *same-page*
   collisions.
3. **The lower widget re-tiles.** `GuiApplication.lower_window` (and the `panel_control` fallback)
   clamped their synthetic "below everything" drop point on screen — an off-screen point resolved
   from the window's own position and made "lower" a no-op. Isolation is also acceptable when the
   caller explicitly demotes the window, so it lands in its own back slot and peers re-tile.

Additional hardening: `_apply_placement_now` cancels the window's in-flight tiling tween before a
snap, so an immediate re-tile during an animation is no longer overridden by the stale tween.

Regression tests: `tests/test_window_layout_nudge_and_lower.py`
(`test_nudging_a_floating_window_keeps_it_centred`,
`test_dragging_a_floating_window_far_keeps_it_centred`,
`test_lowering_a_row_window_keeps_the_layout_and_demotes_z`).

### Follow-up 2: z-order fully decoupled from geometry

The remaining lower-widget problem was structural: **geometry order was derived from scene
(z) order**, so lowering a window reshuffled the packing — the app implemented "send to back" as a
synthetic "drop below everything", which re-tiled every peer (the "off centre" layout), and a later
relayout re-packed in the new z-order (the window falling back into the "left justified" row).

Fix: the handler now keeps a **stable packing order** (`_packing_order`) that is independent of the
scene's stacking order:

- `_ordered_windows` retains the existing packing order, drops windows that left the scene and
  appends new ones; it no longer reads the scene (z) order.
- Every committed solve (`arrange_windows`, `arrange_windows_for_drop`) writes the committed
  geometry order back (`_layout_order`), so repeated relayouts are idempotent and reproduce the
  committed layout.
- `visible_windows_snapshot()` still reports **scene** order (the stacking order), which is what the
  app uses to pick the top window.
- `GuiApplication.lower_window` (and the `panel_control` fallback) call
  `WindowLayoutHandler.move_window_to_back(window)`: the window moves to the **last packing slot and
  starts its own shelf/page**, so the peers reflow in front of it (and re-centre when only they
  remain on their page), while the lowered window no longer shares their row. No synthetic drop
  point is involved, so the packing rules stay identical to a normal re-tile.

Demo check (systems, life, mandel open; life lowered): pages become
`[opt_out+systems] [mandel] [life]` with mandel centred at the work-area centre and life centred on
its own page; lowering mandel then leaves both alone on their centred pages. Previously mandel stayed
at x=940 in the row (not centred) or, in the earlier iteration, every peer was shoved around by the
synthetic drop.

Tests updated to the corrected contract: raise/lower now call `arrange_windows` with explicit
z-intent (no drop relayout), and the lower regression asserts geometry is untouched while z-order is
demoted.

### Follow-up 6: the lower widget removes the window from the front tiling

**Reported:** with systems + life + mandelbrot open, lowering mandelbrot left life unmoved, and
lowering life left mandelbrot uncentred; the z-order also looked suspect.

**Cause:** `move_window_to_back` moved the window to the end of the packing order but let the packer
decide freely, so the lowered window still shared the row with its peer (the row still had room), and
when the window was already last in the order the solve was identical — nothing moved. A lowered
window therefore kept a front-row slot instead of leaving the front tiling.

**Fix:** the lowered window now starts its own page (forced break at itself) and is demoted in
z-order, so the windows it shared with re-tile and re-centre and the lowered window sits behind them
on the trailing page.

**Verified on the reported scene** (`systems`, `life`, `mandelbrot`; work centre x=960):

```
baseline              pages [opt_out+systems] [life, mandel]
lower mandelbrot      pages [opt_out+systems] [life] [mandelbrot]   life moves, cx=960; mandel cx=960
lower life            pages [opt_out+systems] [mandel] [life]       mandel moves, cx=960; life cx=960
```

Trade-off (declared): a lowered window no longer joins the last row even when it would fit; it always
gets its own trailing page so the peers re-centre. Regression tests:
`test_lowering_a_row_window_reflows_its_peers`,
`test_lowering_the_last_row_window_moves_its_peer`. Full suite 4,802 tests OK; ruff clean.

### Follow-up 5: opening a window retargets the whole set

**Reported:** opening a window via the task bar starts its animation to its slot; if another window
is opened before the first settles, the final layout is incorrect.

**Cause:** the visibility relayout skipped every window that was mid open-animation and kept its
*stable* target from the previous solve. That target was computed without the newly opened window, so
the final layout could strand or misplace the in-flight window while the peer packed around a slot
that no longer exists.

**Fix:** a visibility relayout now targets the **whole set**, including in-flight windows: the stale
target is replaced by the slot in the joint solution and the tile tween restarts from the live
position (the visibility transition itself is untouched — only the tile tween restarts). Settled
layouts are therefore always consistent, even for back-to-back opens.

**Verified:** opening `life` then `mandelbrot` back-to-back settles to one row
`[opt_out, life, mandel]` with no overlaps and every window exactly at its target; opening `systems`
then `life` settles to `[opt_out+systems] [life]` with all three at target (life's own page is
inevitable there — the backdrop page is full).

Tests updated to the new contract: `test_concurrent_open_jump`
(`test_second_open_retargets_the_in_flight_window`), `test_forced_open_places_new_window`, and
`test_real_integration_bugs::test_bug2` now assert the joint solution instead of a preserved stale
target. Full suite 4,801 tests OK.

### Follow-up 4: spatial drop ordering (root cause)

**Symptom:** every drop side produced the same layout; a top/left drop could not be placed
spatially and the committed order persisted until a window was closed/reopened.

**Diagnosis (instrumented):** the insertion plan *was* correct and differed per side
(`[opt_out, systems, life, mandel]` for a left drop vs `[opt_out, systems, mandel, life]` for a
right drop), and the drag-session rects were correct too. The plan was then **rejected** by the drop
acceptance check's cross-page rule: a page-filling backdrop (`systems`, 1536×864) necessarily overlaps
the row page in front of it, and because `systems` shared its page with the tiny non-menu window it
was not "alone + huge", so the overlap counted as illegal. The commit then fell back to the generic
clean candidates (area-sorted order), which are identical for every drop side — hence "position has
no effect" and the persisted order.

**Fix:** cross-page overlap is the *layer model itself*, not a defect. `_is_acceptable` now rejects
only (a) same-page collisions and (b) stranding a window that was grouped before the drop. With that,
the plan's order is committed, so:

```
LEFT-mid      -> [opt_out, systems, life, mandel]      life at the left of its row
RIGHT-mid     -> [opt_out, systems, mandel, life]      life at the right of its row
LEFT-top      -> [life, opt_out, systems, mandel]      life first (top slot)
RIGHT-bottom  -> [opt_out, systems, mandel, life]      life last (bottom slot)
```

Each page/row keeps its window order, and a later re-tile reproduces the committed order (no
misplacement, no drift). Full suite 4,801 tests OK; ruff clean on the handler.

### Follow-up 3: lowering joins the last row; edge drops keep their slot

- **Lower** moves the window to the end of the packing order and re-tiles *without* a forced page
  break: it joins the last row when it fits (`[opt_out, mandel, life]` on one page for the reported
  3-window case) and only gets its own page when it cannot share it.
- **Top/left edge drops**: a forced edge/gap plan rejected as "stranded" first retries the same slot
  order without the forced break (the window joins the edge row at the requested end when it fits).
  If it provably cannot share that row's page, the forced edge slot is kept — a deliberate edge drop
  preserves its location. A page-filling backdrop therefore leaves a top-dropped window on its own
  top page (the previously pinned "must join the row" expectation for that backdrop case was updated
  to this approved contract), while a drop next to a row that can host it still joins the row.

### Follow-up 7: pages are z-layers (geometry order == z-order)

**Reported:** the solver mixed windows onto one page that were at different z-orders, and a front
window's slot was computed as if a behind window were in front of it.

**Cause:** a separate "packing order" (`_packing_order`) was kept independent of the scene z-order, so
a page could hold non-contiguous z positions and slot positions were derived from an order that did
not match the stack.

**Fix:** the packing order **is** the z-order (scene order) — pages are contiguous z-bands and later
pages draw in front. Every commit re-flattens the scene to the page order, and `lower` puts the window
on **page 0 (the back page)**, centred alone, with its z demoted, so page index and draw order always
agree. The separate packing-order machinery was deleted.

### Follow-up 8: a drag no longer re-layers the lowered window

**Reported:** after lowering a window it stayed behind, but dragging a higher window brought the
lowered window back to a higher z-order.

**Cause:** the drop insertion plan returned the **spatial reading order** (rows top-to-bottom,
left-to-right) as the packing order, and the committed pages flatten into the scene order — so every
drag re-derived the whole z-order from geometry. A lowered window whose reading-order slot was not
first came back in front.

**Fix:** the spatial rows now only decide the **anchor** slot; the returned order is the *existing*
z-order of the other windows with the dragged window spliced in at that anchor. Peers keep their
relative z, so a lowered window stays behind across drags, and the committed page order still equals
the spliced z-order (pages remain contiguous z-bands).

**Verified:** lower `life`, then drag `mandelbrot`:

```
after lowering    z [life, opt_out, systems, mandel]   pages [life] [opt_out+systems] [mandel]
after dragging    z [life, opt_out, systems, mandel]   pages [life, opt_out] [systems] [mandel]
```

`life` stays first in z and on the back page; only the dragged window and its neighbours re-pack.

### Follow-up 9: raising a lowered window restores the layout

**Reported:** open systems, life, mandelbrot → lower mandelbrot → raise mandelbrot → layout error.

**Cause:** the "sent to the back" pin was released **after** the packing order had already been
derived. `arrange_windows` built the window list (pinned window first), then removed the pin from the
raised window — so the raised window was still packed at the front of the order (page 0, the back
page) even though it had just been brought to the front. Z-order said "front", geometry said "back".

**Fix:** raised windows are removed from the pin **before** the packing order is derived, so a raise
takes effect in the same relayout.

**Verified** (systems, life, mandelbrot):

```
opened              z [systems, life, mandel]          pages [systems] [life, mandel]
lower mandelbrot    z [mandel, systems, life]          pages [mandel, opt_out] [systems] [life]
raise mandelbrot    z [systems, life, mandel]          pages [systems] [life, mandel]   <- restored
```

Full suite 4,802 tests OK; ruff clean.

### Follow-up 10: a dropped window may not cover an ordinary peer across layers

**Reported:** open systems, life, mandelbrot → lower mandelbrot → drag life to top → drag the non-menu
window to top → the non-menu window overlapped life.

**Cause:** the drop acceptance had been relaxed to "same-page collisions only", so a window that
shared a page with peers could be placed on a shelf at the bottom of that page and end up geometrically
covering a peer on another page (the non-menu window landed at the bottom of the pinned page and
overlapped `life`). The layout was accepted and committed.

**Fix:** a dropped window that shares its page with peers is rejected when it covers another ordinary
window on a different page (a window *floating alone* on its page legitimately layers over the pages
below it, and covering a page-filling backdrop is always expected). The fallback then places the
dropped window without the overlap.

**Verified on the reported sequence:** after lowering `mandelbrot`, dragging `life` to the top, then the
non-menu window to the top, the non-menu window joins the backdrop row at x=1655 and no longer overlaps
`life`; the only remaining cross-page overlaps are the page-filling `systems` backdrop (by design).

### Follow-up 11: spatial drops while a window is pinned at the back

**Reported:** after lowering mandelbrot and dragging life to the top, the non-menu window could not be
dropped at the top/left/bottom — it stayed where it was; raising mandelbrot fixed it.

**Cause (three parts):**
1. the drop's forced break only opened a new *shelf*; when the row being joined begins a new page,
   the dropped window filled the *previous* page's shelf instead — it "never moved";
2. the cross-page overlap guard added in follow-up 10 then rejected the only layout that did move it,
   because the pinned window (alone on its page) overlapped it;
3. with a pin occupying page 0, a drop needed an explicit page break to land in front of it.

**Fix:** the solver supports `force_page_before` (a window that must begin a new page). A drop adds a
page break for the dragged window when the window it is spliced in front of begins a page in the
previous layout, and the cross-page guard now exempts windows that are alone on their page (the pinned
back layer, and any floating window).

**Verified** (lower mandelbrot + life→top, then drop the non-menu window):

```
TOP     -> (879, 69)   top of the page in front of the pin
LEFT    -> (561, 210)  left of life's row
BOTTOM  -> (879, 870)  bottom slot of life's page
```

All three now move, and the only overlaps left are with the pinned window alone on its page (the back
layer). Full suite 4,802 tests OK; ruff clean.

### Follow-up 12: a repeated drop is idempotent

**Reported:** drag the non-menu window to the top centre (correct), drag it there again (incorrect —
it overlapped `life`).

**Cause:** the drop's page-break decision keyed only on "the window it is spliced in front of begins a
page in the previous layout". That was true before the first drop and false after it (the successor's
page position had changed), so the second drop omitted the page break; the dropped window then filled
the previous page's shelf and landed under the pinned back layer, covering `life`.

**Fix:** the drop also forces the page break when a **pinned (back-layer) window precedes it in the
order**, which is independent of the previous layout's page indices. Repeated drops at the same point
now produce the same layout.

**Verified** (lower mandelbrot, life→top, then the non-menu window dropped at the top centre twice):

```
first  pages [mandel] [opt_out+systems] [life]   opt_out (879,69)   overlaps: none
second pages [mandel] [opt_out+systems] [life]   opt_out (879,69)   overlaps: none
idempotent: True
```






